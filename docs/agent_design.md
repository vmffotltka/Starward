# Agent 설계 문서

> 그래프 구조 원본(mermaid): [verification/agent_graph.md](verification/agent_graph.md) · 기획: [planning.md](planning.md)

## 1. 구조 개요

```
                         ┌──────────── 이벤트 버스 (발행만, 구독자를 모름) ────────────┐
사용자 ─▶ FastAPI ─▶ 메인 Agent (LangGraph) ──emit──▶ │ RunEmitter.trace (응답·SSE)          │
                         │                             │ 로깅 서브 Agent (구독) ─▶ SQLite 실행 로그 │
                         ▼                             │        └ run_end 시 규칙 판정(+이상 시 LLM 진단) │
                   Tool 레지스트리 ─▶ 외부 API 5종 / 로컬 서버 API 3종     └──────────────────────────┘
```

두 가지 실행 구조를 설정으로 고른다 (`AGENT_MODE`).

| 구조 | 그래프 |
|---|---|
| 단일 Agent (필수, 기본) | `analyze → plan → execute → judge → (replan → execute)* → targets → respond` (+ `save`, `calendar`) |
| Planner·Worker (심화 F3021) | `analyze → planner → worker → verify → judge → (replan → planner → worker → verify)* → targets → respond` |

`targets` 는 관측 계획에서 추천 후보가 있을 때만 거친다 (없으면 `judge → respond`).

## 2. 실행 단계와 단계별 입출력 (단일 Agent)

| 노드 | LLM | 입력 (상태) | 출력 (상태) | 하는 일 |
|---|---|---|---|---|
| `analyze` (F3005) | O | `message`, `memory` | `intent`, `conditions`, `condition_changes`, `missing`, `save_choice`, `calendar_plan_id` | 의도 분류(PLAN/FACT/SAVE/CALENDAR/CHAT)와 조건 추출 → 규칙으로 형식 검사(`sanitize`)·병합(`merge`)·되묻기 판단 |
| `plan` (F3006) | O | `intent`, `conditions` | `plan[]`, `exec`, `missing` | LLM 이 Tool 설명만 보고 선택 → 규칙으로 보정(`validate_plan`) → 실행 파라미터(`build_exec`) |
| `execute` (F3007) | X | `plan`, `exec`, `conditions` | `site_runs[]`, `origin`, `extra`, `errors`, `tool_memo` | 계획대로 Tool 호출, 앞 결과로 다음 인자 채움, 관측지별 병렬, 실패는 기록 후 계속 |
| `judge` (F3008) | X | `site_runs`, `extra.schedule`, `conditions` | `candidates[]`, `need_replan`, `stop_reason` | 계산식으로 후보별 판정·원인, 재계획 여부와 전략 결정 |
| `replan` (F3009) | X | `exec`, `candidates` | `exec`(바뀐 파라미터), `replan_count`, `replan_history` | 규칙으로 고른 전략을 실행 파라미터에 반영 |
| `targets` | X | `candidates`, `plan` | `candidates[].targets` | 추천 후보(상위 3곳)의 관측 구간에 `get_sky_targets` 호출 → 그 시간에 보이는 행성·별자리·성단을 후보에 붙임 |
| `respond` (F3011) | O | 전부 | `reply`, `status`, `memory_candidates`, `suggestions` | 계산 결과 JSON 으로 응답 문장 생성 (숫자·천체 이름은 그대로). 문장은 토큰 단위로 화면에 스트리밍. 동시에(병렬) 후속 질문 LLM 호출 |
| (`run_turn` 마무리) | X | 최종 상태 | `suggestions[]` | LLM 후속 질문을 규칙으로 거름(길이·중복·저장 요청 제외, 계획이면 "1번 저장해줘" 앞에), LLM 실패·되묻기·저장·캘린더는 규칙 제안 (`agent/suggest.py`) |

**대화 저장 (대화 목록)**: `run_turn` 이 끝날 때마다 `storage/conversations.py` 에 요청 문장·화면용 응답 요약(답변·후보 카드·조건)과
대화 맥락(memory)을 저장한다. 플래너 왼쪽 대화 목록에서 예전 대화를 다시 열 수 있고, 서버를 다시 켠 뒤에도 `memory.load` 가 저장된 맥락을
불러와 "1번 저장해줘" 같은 후속 요청이 이어진다. 실행 로그(로깅 Agent 소유, 수정 불가)와는 따로 저장·삭제한다.

**답변 스트리밍**: `respond` 의 LLM 문장은 `RunEmitter.delta()` 로 조각마다 `stream_bus` 에 흘리고, SSE(`/api/chat/stream`)가 `delta` 이벤트로
화면에 보낸다. 조각은 실행 기록(trace·로깅 Agent)에는 남기지 않는다. 계산 결과와 어긋나 템플릿으로 바뀐 경우에도 마지막 `result` 가 화면을 덮어써 최종 문장이 기준이 된다.
| `save` (F3015) | X | `memory.last_candidates`, `save_choice` | `saved_plan`, `overlaps` | 사용자가 고른 후보를 저장 (Tool 아님) |
| `calendar` (F3023) | X | `calendar_plan_id` | `calendar_result` | `register_calendar(plan_id)` 호출 |

### 2.1 계획 수립 조건 (F3006)

- LLM 이 고른 Tool 을 규칙으로 바로잡고, 바로잡은 내용은 `plan_corrected` 이벤트로 남긴다.
  - PLAN 에는 관측지 검색 · 어두운 시간 · 단기예보가 반드시 필요 / 출발지+시간 제약이 있으면 이동 시간 / 일정 조회
  - 유성우인데 날짜가 없으면 천문현상 추가 / 출발지 없으면 이동 시간 제외 / PLAN 에서 RAG 제외
  - PLAN 에는 볼거리(`get_sky_targets`) 추가 / 볼거리가 있으면 관측 구간을 위해 어두운 시간 추가
  - FACT 에서 사용자가 말한 지역이면 관측지 검색 대신 그 지역 좌표 사용
- Tool 이 필요 없는 요청(CHAT)과 조건이 부족한 요청(되묻기)은 `plan` 을 건너뛰고 바로 `respond`.
- 되묻기 조건 (규칙): 귀가·출발 시각은 있는데 출발지가 없음 / 출발지·관측지·지역이 모두 없음 / 날짜를 해석할 수 없음 /
  FACT 인데 기준 장소가 없음 / 저장·등록할 대상이 없음.

### 2.2 제약 판단 계산식 (F3008)

밤 D, 관측지 s:
1. 어두운 시간 `[저녁 천문박명 종료(D), 아침 천문박명 시작(D+1)]` — 출몰시각 2일치
2. 달 떠 있는 구간: D, D+1 의 월출·월몰을 시간순으로, 시작 시점 상태는 직전 사건(없으면 첫 사건의 반대)
3. `windows` = 어두운 시간 − 달 구간 (목표가 달빛 무관이면 어두운 시간 전체)
4. 철수 시한 `leave_by = min(귀가 시각 − 귀가 이동 시간(철수 시각 출발 기준 실측), 체류 한계)`, 도착 `arrive = 출발 + 이동`.
   출발 시각을 말하지 않았으면 가는 길 이동 시간(관측 구간 시작 90분 전 출발 기준 실측)으로 **출발 시한 `depart_by = 관측 시작 − 이동`** 을 역산해 제시
5. 다른 일정: `[일정 시작 − 이동, 일정 끝 + 이동]` 제외 (F3023)
6. 하늘: 맑음(SKY1·PTY0) / 구름많음(SKY3) / 흐림·비 → 판정 `충족 > 부분 충족 > 날씨 미확인(예보 없음) > 불충족`
7. 가장 긴 연속 구간 ≥ 최소 관측 시간(기본 60분)
8. 불충족 원인: `moon`(시간 제약 안에 달 없는 시간 부족) · `dark` · `time`(이동 때문) · `schedule` · `weather` · `no_route`

외부 API 로 확인할 수 없는 값은 만들지 않는다: 관측지 운영 시간·광공해는 판단에 쓰지 않고, 광공해 대신 "출발지에서 직선 30km 이상"을 **명시한 대체 기준**으로 쓴다. 예보가 없으면 날씨를 판정하지 않는다.

## 3. 재계획 (F3009)

- **수행 조건**: `충족` 후보 0개 + 원인이 바뀔 수 있는 것 + 횟수 < 상한(`MAX_REPLAN=3`)
- **수행하지 않음**: 키 누락·인증·호출 한도(즉시 안내), 필수 조건 부족(되묻기), 충족 후보 있음, 적용 가능한 전략 없음(`exhausted` — 어떤 조건을 바꾸면 되는지 안내)
- **사용자가 명시한 값(날짜·출발지·귀가 시각·지목한 관측지)은 바꾸지 않는다.**
- **원인 → 전략** (적용 가능한 것 중 아직 안 쓴 것)

| 원인 | 전략 순서 |
|---|---|
| `time` 이동 때문에 시간 부족 | 더 가까운 관측지 → 다른 날짜 → 목표 낮추기 |
| `moon` 달빛 | 다른 날짜 → 목표 낮추기(달빛 무관 관측) |
| `dark` 시각 제약 안의 어둠 자체가 부족 | 다른 날짜 (관측지를 바꿔도 늘지 않음) |
| `weather` / 부분 충족만 | 다른 관측지 → 다른 날짜 |
| `weather_unknown` 예보 범위 밖 | 다른 날짜 |
| `schedule` 다른 일정 | 다른 날짜 |
| `no_site` / `no_route` | 거리 조건 완화 / 다른 관측지 |

- **결과 재사용**: 같은 실행에서 같은 Tool·같은 인자는 다시 부르지 않고 이전 결과를 쓴다 (`tool_reused` 이벤트). 외부 응답도 캐시(출몰시각 0.1° 단위, 예보 격자·발표시각, 길찾기 출발 시 단위).
- 상한 도달 시 `replan_stop(reason=limit)` 후 사유와 함께 응답 (`limit_reached`).

## 4. 메인 Agent 와 로깅 Agent (F3012, F3013, F3020)

1. `run_turn` 이 요청마다 `RunEmitter(session_id, run_id)` 를 만든다. 노드는 `traced` 데코레이터로 진입·종료(`node_start/end`)를,
   `call_tool` 로 Tool 요청·응답·소요 시간을, LLM 판단(`llm_decision`: 의도·계획과 이유)을 발행한다.
2. 발행은 `EventBus.publish()` — 구독자 목록만 순회하고, 구독자 예외는 버스가 삼킨다. **메인 Agent 는 로깅 Agent 를 모른다.**
   → 로깅 Agent 를 끄거나(`LOGGING_AGENT=off`) 고장 나도 응답은 정상 (검증: `verify_api.py`).
3. 로깅 Agent 는 받은 이벤트를 **그대로** SQLite(`events`)에 발생 순서대로 덧붙인다. LLM 없음, 요약 없음, 저장 실패는 무시.
4. `run_end` 를 받으면 별도 스레드에서 규칙 판정(반복 호출·재계획 과다·계획 외 호출·응답 없는 호출·응답 불일치, 근거 없으면 '판정 불가')을
   저장하고, **경고가 있을 때만** LLM 으로 원인을 3문장 이내로 진단해 판정과 따로 저장한다.
5. 메인 Agent 는 다음 요청 시작 때 같은 세션의 직전 판정을 읽어 `evaluation_referenced` 로 남긴다. Planner·Worker 구조에서는
   실행 중에 같은 규칙으로 검증해(`verify`) 이상이면 Planner 가 작업 목록을 다시 짠다.

## 5. 대화 맥락 (F3010)

| 보관 | 보관하지 않음 |
|---|---|
| 병합된 조건(기준·선호·제약), 직전 추천 후보 요약(번호·관측지·밤·관측 구간·판정·이동), 이미 본 관측지 id, 최근 대화 6턴, 마지막 저장 계획 id | Tool 원본 응답, API 키, 오류 상세 |

- 보관 위치: 서버 메모리 + 대화 저장소(`conversations.memory_json`, SQLite). 서버를 다시 켜도 같은 세션이면 저장된 맥락을 불러온다.
  실행 로그(로깅 Agent 소유)와는 따로 저장하며, 대화를 지우면 맥락도 함께 지운다.
- 갱신: `analyze` 가 **바뀐 조건만** 출력 → 기존 조건에 덮어씀(`merge`), 취소한 조건은 `clear_fields`, 새 요청이면 `reset`.
- "같은 날 다른 관측지로" → 날짜·출발지·귀가 시각 유지 + `exclude_previous_sites` 로 이미 본 관측지 제외.
- PLAN 일 때만 조건을 저장한다 (FACT 질문의 장소가 계획 조건을 오염시키지 않게).

## 6. 응답 생성 안전장치 (F3011)

- LLM 에는 계산 결과 JSON 만 준다: 추천(번호·관측 구간·판정·근거), 제외 후보와 사유, 판단 기준, 재계획 이력, 추정 표시.
- 추천 후보 이름이 응답에 빠지면 LLM 응답을 버리고 규칙 템플릿으로 답한다 (`llm_output_rejected`).
- 화면의 후보 카드는 LLM 문장이 아니라 계산 결과에서 직접 그린다 → 숫자는 항상 계산값.
- RAG 근거 문서 링크는 시스템이 직접 붙인다.

## 7. Planner · Worker 구조 (심화 F3021)

### 7.1 역할과 주고받는 형식

| Agent | 역할 | 보내는 것 |
|---|---|---|
| Planner | 요청을 작업 목록으로 분해, Worker 보고·로깅 Agent 검증을 재계획에 반영 | `task_list`: `[{task_id, tool, purpose, args, fixed[], for_each}]` |
| Worker | 작업 목록대로 Tool 수행, 고칠 수 있는 실패만 스스로 처리 | `worker_report`: `{round, tasks:[{task_id, tool, status, done, failed, reused, retries}], escalations[]}` |
| 로깅 Agent | 수행 결과 검증 (규칙), 실행 후 판정·진단 | `verification`: `{verdict, warnings[]}` |

`fixed` = 사용자 조건으로 채운 인자 (출발지 좌표, 사용자가 말한 날짜, 최대 거리, 이미 본 관측지). Worker 는 바꿀 수 없다.

### 7.2 LLM 호출 조건

| Agent | LLM 을 호출하는 조건 | 호출하지 않는 조건 |
|---|---|---|
| Planner | FACT 의 Tool 선택(질문마다 필요한 Tool 이 다름), 규칙에 없는 Worker 보고(되물을지/계속할지) | 관측 계획(작업 목록이 정해져 있음), 재계획 전략 선택(judge 규칙), 지목한 관측지 못 찾음(되묻기 규칙), 로깅 Agent 이상 판정(재구성 규칙) |
| Worker | `NO_RESULT`·`NO_ROUTE`·`INVALID_INPUT` 이고 고칠 수 있는 인자가 남은 실패 → 재시도/건너뜀/계획 변경 요청 | 정상 경로(0회), 치명적 실패(`NO_API_KEY`·`AUTH_ERROR`·`RATE_LIMIT`), 필수 인자 누락(`MISSING_ARG`), 고칠 인자가 없는 실패, `WORKER_LLM=off` |
| 로깅 Agent | 규칙 판정에서 경고가 나온 실행의 원인 진단 | 수집·저장, 정상·판정 불가 실행, 실행 중 검증(`verify`) |
| (응답 단계, 두 구조 공통) | 의도 분석 1회, 계획 Tool 선택 1회(단일 구조·FACT), 응답 문장 1회, 후속 질문 1회(확장 X3002 — 응답과 병렬, 실행 흐름을 바꾸지 않음) | 되묻기·저장·캘린더 등록(규칙 응답), 볼거리 계산(`targets`, 규칙), 후속 질문이 실패하면 규칙 제안으로 대신 |

- Worker 재시도는 **같은 Tool** 로만, 상한(`WORKER_MAX_RETRY=2`) 안에서. LLM 이 고정 인자를 바꾸자고 하면 규칙으로 거부하고 Planner 에 보고.
- Worker 가 해결하지 못한 실패는 `escalation` 으로 Planner 에 전달 → Planner 가 재계획(되묻기 / 나머지로 계속)에 반영.
- 비교 결과: [verification/mode_comparison.md](verification/mode_comparison.md) — 단일 구조와 Planner·Worker 의 재계획 횟수·LLM 호출 수·응답 시간, Worker LLM 켬/끔 비교.
