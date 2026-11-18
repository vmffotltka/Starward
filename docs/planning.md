# 천체 관측 플래너 — 프로젝트 기획 (명세 2.1 ~ 2.5)

> 상태: 1일차 초안 (2026-11-18). 기획 검증 결과는 [verification/plan_check.md](verification/plan_check.md), API 출처·이용 조건은 [api_sources.md](api_sources.md).

---

## 2.1 도메인 확정

**서비스 한 줄 소개**: "이번 주 금·토 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전엔 귀가" 같은 요청에 대해,
**달 없는 어두운 시간 × 맑은 하늘 × 이동 시간**을 실제 API 값으로 계산해서 관측 계획(관측지, 날짜, 관측 시각, 출발·철수 시각)을 제안한다.

### 도메인 선택 조건 충족 근거

| 조건 | 근거 |
|---|---|
| 서로 다른 정보를 주는 외부 API 3종 이상 | 천문연 출몰시각(어두운 시간·달), 천문연 천문현상(유성우 등 이벤트), 기상청 단기예보(구름·강수), 카카오 로컬(관측지 위치), 카카오모빌리티(이동 시간) — 4개 기관 5종, **1일차 11:49 호출 확인 완료** |
| Tool 결과와 제약을 비교해야 답할 수 있는 요청 | 아래 대표 요청 R1~R4 (LLM 만으로는 그날의 월몰 시각·구름 예보·실제 이동 시간을 모름) |
| 재계획이 의미가 있음 | 조건 불충족 시 다른 날짜 → 더 가까운/다른 관측지 → 목표 낮추기(달빛 무관 관측) 순으로 대안이 실제로 달라짐 |
| 저장·조회·수정·삭제할 결과물 | **관측 계획** (관측지, 밤 날짜, 관측 시작·종료, 출발·철수 시각, 목표, 판단 근거) |
| 위험 도메인 여부 | 건강·금융 아님 → 면책 문구 의무 없음. 단, 야간 산간 이동이 많아 "야간 운전·결빙 주의" 한 줄 안내는 응답 하단에 둔다(선택). |

---

## 2.2 서비스 시나리오 설계

### 의도(intent) 분류

| 의도 | 예시 | Tool 사용 |
|---|---|---|
| `PLAN` 관측 계획 수립 | "금·토 밤에 별 보러 가고 싶어, 서울 출발, 2시 전 귀가" | O |
| `FACT` 사실 조회 | "오늘 서울 월몰 몇 시야?", "이번 달 유성우 있어?" | O (필요한 것만) |
| `SAVE` 계획 확정·저장 | "1번으로 저장해줘" | X (실행 흐름이 직접 저장) |
| `CHAT` 그 밖의 대화 | "안녕", "어떻게 써?" | X |

### 조건 분류

| 구분 | 항목 | 비고 |
|---|---|---|
| 기준 조건 | 밤 날짜(또는 범위), 출발지 | "금요일 밤" = 금 저녁 ~ 토 새벽. 날짜 없으면 **오늘부터 3밤**(기본값, 응답에 명시) |
| 선호 조건 | 관측 목표(은하수·유성우·별 일반 / 달빛 무관), 관측지 이름 또는 지역, 최대 이동 거리 | 목표 없으면 "별 일반"(= 달 피하기) |
| 제약 조건 | 귀가 시각(`return_by`), 출발 가능 시각(`depart_after`), 최소 관측 시간 | 최소 관측 시간 기본값 60분(설정값, 응답에 판단 기준으로 표시). 0~6시는 밤 날짜의 **다음 날**로 해석 |

뽑지 못한 조건은 임의로 채우지 않고 비워 둔다. (기본값이 있는 항목은 "기본값 적용"으로 표시)

### 되묻기 (Tool 호출 전)
- 귀가 시각 제약은 있는데 **출발지가 없음** → 이동 시간을 계산할 시작점이 없으므로 되묻는다.
- **출발지도, 관측지/지역도 없음** → 관측지를 찾을 기준이 없으므로 되묻는다.
- 날짜를 해석할 수 없음("다음에", "언젠가") → 되묻는다.

### 대표 요청 (명세 4.7 의 경우를 모두 포함)

| # | 요청 | 경우 | Tool 호출 순서 | 기대 동작 |
|---|---|---|---|---|
| R1 | "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어" | 한 번에 충족 | 관측지 검색 → 어두운 시간 → 단기예보 | 2026-11-18 실측: 달 없는 시간 00:57~05:38, 23시 이후 맑음 → **00:57~04:00 관측 가능** |
| R2 | "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해" | 재계획 | 관측지 검색 → 어두운 시간 → 단기예보 → 이동 시간 | 별마로: 귀가 152분 → 23:28 철수 필요, 어두운 시간은 00:57부터 → 불충족 → **재계획(더 가까운 관측지)** → 그래도 달 때문에 부족하면 **목표 낮추기** 제안 |
| R3 | "금요일 밤 서울 출발, 은하수 보고 저녁 7시 반 전엔 귀가" | 상한 도달 | R2 와 같음 | 천문박명 종료 ~18:45, 귀가까지 45분뿐인데 이동 시간까지 빼면 최소 관측 60분 불가 → 관측지·목표를 바꿔도 불충족 → **3회 후 중단, 조건 조정 되묻기** |
| R4 | "12월 14일 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발" | Tool 실패 | 천문현상 → 관측지 검색 → 어두운 시간 → 단기예보(**NO_FORECAST**) → 이동 시간 | 예보 범위 밖 → 날씨는 판단하지 않고 "예보 없음(추정)" 명시, 어두운 시간·이동 시간만으로 계획 제시 |
| R5 | "안녕, 이거 어떻게 써?" | Tool 불필요 | 없음 | 계획 단계 건너뜀, 사용법 안내 |
| R6 | "새벽 2시 전엔 돌아와야 해" | 되묻기 | 없음 | 출발지·날짜 되묻기 |
| R7 | (R2 이후) "같은 날 다른 관측지로 찾아줘" | 대화 맥락 | 관측지 검색(제외 목록) → … | 날짜·출발지·귀가 시각 유지, 관측지만 다시 구성 |
| R8 | "오늘 서울 월몰 몇 시야?" | 사실 조회 | 어두운 시간 | 출몰시각만 호출 |

### 저장할 결과물 — 관측 계획
- 핵심 값: 관측지(이름·주소·좌표·링크), **밤 날짜**, 관측 시작·종료 시각, 출발 시각·철수 시각(있으면), 관측 목표, 판단 근거(어두운 시간, 달, 구름, 이동 시간, 출처), 메모, 생성 일시·수정 일시
- **겹침 처리**: 같은 밤 날짜에 `[출발(없으면 관측 시작), 귀가(없으면 관측 종료))` 구간이 겹치는 계획이 있으면 **저장은 하고** 겹치는 계획 목록을 저장 결과와 함께 돌려준다.

---

## 2.3 Tool 설계

### 공통 응답 형식
```json
{ "ok": true,  "data": { ... }, "meta": { "source": "KASI", "requested": {...}, "actual": {...}, "estimated": false } }
{ "ok": false, "error": { "code": "NO_FORECAST", "message": "..." }, "meta": { ... } }
```
- Tool 은 예외를 밖으로 던지지 않는다. 모든 예외는 실패 코드로 바꾼다.
- `meta.estimated = true` 이면 요청 기준과 실제 조회 기준이 다르다는 뜻 (예: 날짜 기본값 적용, 예보 일부만 존재).

### 실패 코드

| 코드 | 의미 | 재계획 | 화면 안내 |
|---|---|---|---|
| `NO_API_KEY` | 환경변수에 키 없음 | X | 설정 안내 |
| `AUTH_ERROR` | 키 미등록·오류 | X | 설정 안내 (키 값은 노출하지 않음) |
| `RATE_LIMIT` | 호출 한도 초과 | X | 잠시 후 재시도 안내 |
| `INVALID_INPUT` | 날짜 형식·좌표 범위 오류 | X | 되묻기 |
| `NO_RESULT` | 검색/조회 결과 없음 | O (다른 관측지·날짜) | — |
| `NO_FORECAST` | 예보 범위(오늘~+4일) 밖 | X (판단 보류 + 추정 명시) | "예보 없음" 표시 |
| `NO_ROUTE` | 경로 없음 | O (다른 관측지) | — |
| `NETWORK_ERROR` / `API_ERROR` | 네트워크·기타 | X (사유 기록 후 다음 단계 진행) | Tool 실패 안내 |

### 외부 API 툴 (필수)

| Tool | 명세 | 설명 (= 언제 쓰는가) | 입력 | 출력 핵심 |
|---|---|---|---|---|
| `get_dark_windows` | F3002 후보 조회 | 관측 날짜와 위치가 정해졌을 때, 각 밤에 하늘이 완전히 어둡고 달이 없는 시간대 후보를 구해야 하면 호출. 날씨는 알려주지 않음 | `lat`, `lon`, `dates?`(기본 오늘부터 3밤), `moon_policy`(`avoid`/`ignore`) | 밤마다 `night_id`, 천문박명 종료·시작, 달 떠 있는 구간, **관측 가능 구간 목록** |
| `get_astro_events` | F3002 보충 | 유성우 등 천문 현상을 보려 하거나, 날짜를 정하지 않아 현상이 있는 밤을 후보에 넣어야 할 때 | `year`, `month` | 현상 목록(날짜·시각·이름), 월간 설명 |
| `get_sky_forecast` | F3003 상세정보 | 후보 밤과 관측지가 정해진 뒤, 그 시간대에 구름·비로 관측이 막히는지 판단해야 할 때. 오늘~4일 뒤까지만 가능 | `lat`, `lon`, `date` | 시간별 `SKY`/`PTY`/`POP`, 예보가 있는 구간, 발표 시각 |
| `search_observation_sites` | F3004 보조 | 관측 장소를 정하지 않았거나 특정 장소의 위치가 필요할 때. 출발지 좌표를 주면 가까운 순 | `query`(기본 "천문대"), `origin_lat?`, `origin_lon?`, `max_km?`, `exclude_ids?` | 관측지 `site_id`, 이름, 주소, 좌표, 링크, 거리 |
| `get_drive_time` | F3004 보조 | 출발지·관측지가 정해지고 도착·귀가 시각 제약이 있을 때, 그 시각 출발 기준 이동 시간이 필요할 때 | `from`, `to`, `depart_at` | 소요 분, 거리 km |

> 카카오 키워드 검색의 `radius` 상한은 20km 이므로, "서울 근처"처럼 넓은 범위는 `sort=distance` 로 받은 뒤 `max_km` 로 직접 거른다.

### Tool 간 값 전달
```
search_observation_sites ──(site.lat, site.lon)──▶ get_dark_windows / get_sky_forecast / get_drive_time
get_astro_events ──(현상 날짜)──▶ get_dark_windows.dates
get_dark_windows ──(night.date, 관측 구간 끝)──▶ get_sky_forecast.date / get_drive_time.depart_at(귀가편)
```

### Tool 로 두지 않는 것 (실행 흐름이 직접 수행)
위경도 → 기상청 격자 변환, 관측 가능 시간 계산(구간 연산), 제약 판단, 재계획 전략 선택, 계획 저장 — 모델 판단이 필요 없는 계산이거나 사용자가 이미 정한 값을 다루는 작업.

### 로컬 서버 API 툴 (심화 후보)
- `get_saved_plans(date)` / `register_calendar(plan_id)` — F3023 일정 조회·등록 (등록은 계획 식별자만 입력)
- `search_astro_guide(query)` — F3022 RAG (관측 요령·천체 설명 문서)

---

## 2.4 Agent 실행 흐름 설계

### LangGraph 노드
```
analyze ──▶ (CHAT) ─────────────────────────────────────────▶ respond
   │  └──▶ (조건 부족) ─────────────────────────────────────▶ respond(되묻기)
   │  └──▶ (SAVE) ──▶ save ────────────────────────────────▶ respond
   └──▶ plan ──▶ execute ──▶ judge ──(충족 or 재계획 불가)──▶ respond
                    ▲                  │
                    └──── replan ◀─────┘ (충족 후보 0 & 재계획 가능 & 횟수 < 3)
```

| 노드 | LLM | 입력 → 출력 |
|---|---|---|
| `analyze` | O (구조화 출력) | 사용자 메시지 + 이전 조건 → `intent`, `conditions`(변경된 것만), `missing`, `reason` |
| `plan` | O (Tool 명세를 보고 선택) | 조건 → `plan: [{tool, args, args_from}]`. 레지스트리에 없는 Tool·필수 인자 누락은 규칙으로 걸러냄 |
| `execute` | X | 계획대로 호출, 앞 Tool 결과로 인자 채움, **캐시 재사용**, 실패는 기록 후 계속 |
| `judge` | X (계산식) | Tool 결과 → 후보별 관측 가능 구간·충족 여부·제외 사유 |
| `replan` | X (규칙) | 실패 원인 → 다음 전략, `replan_count += 1` |
| `respond` | O | 계산 결과(숫자는 그대로) → 자연어 응답 + 판단 기준 + 근거 Tool + 제외 사유 |

### 제약 판단 계산식 (F3008)
밤 날짜 D, 관측지 s 에 대해:

1. **어두운 시간** `dark = [aste(D), astm(D+1)]` — 출몰시각 D, D+1 두 번 호출
2. **달 떠 있는 구간** `moon_up`: D, D+1 의 월출·월몰을 시간순으로 놓고, `dark` 시작 시점의 달 상태는 "그 전 마지막 사건"(없으면 첫 사건의 반대)으로 정함. 빈 값 = 그날 해당 사건 없음
3. **달 없는 어두운 시간** `moonless = dark − moon_up` (목표가 달빛 무관이면 `moonless = dark`)
4. **맑은 시간** `clear = { h ∈ 예보 | SKY = 1(맑음) and PTY = 0 }` 을 1시간 구간으로 이어 붙임. 예보 없음 → 날씨 판단 보류
5. **시간 제약**
   - 도착 가능 시각 `arrive = depart_after + T_go` (출발 시각 말했을 때만)
   - 철수 시한 `leave_by = return_by − T_back`, `T_back` 은 **철수 예정 시각 출발 기준** 길찾기 값
6. `usable = moonless ∩ clear ∩ [arrive, leave_by]`
7. **충족**: `usable` 의 가장 긴 구간 ≥ 최소 관측 시간(기본 60분)
   - 예보 없음이면 `moonless ∩ [arrive, leave_by]` 로 계산하고 "날씨 미확인(추정)"으로 표시 — 충족으로 단정하지 않음
8. **순위**: 관측 가능 시간 긴 순 → 이동 시간 짧은 순

실측 예시 (2026-11-18, 서울 출발, 2시 귀가, 별마로천문대): `moonless = 00:57~05:38`, `T_back = 152분` → `leave_by = 23:28` → `usable = ∅` → **불충족, 사유: 철수 시한(23:28) 전에 달이 지지 않음**.

### 재계획 (F3009)
- **수행 조건**: 충족 후보 0개 **이고** 원인이 바꿀 수 있는 것(달·날씨·이동 시간·`NO_RESULT`·`NO_ROUTE`)일 때
- **수행하지 않는 조건**: `NO_API_KEY`·`AUTH_ERROR`·`RATE_LIMIT`·`INVALID_INPUT`, 필수 조건 부족(→ 되묻기), 충족 후보가 1개 이상
- **상한**: 3회 (`MAX_REPLAN`). 도달 시 중단하고 사유 + "어떤 조건을 바꾸면 되는지" 되묻기
- **원칙**: 사용자가 **명시한 값(날짜 범위, 출발지, 귀가 시각, 지목한 관측지)은 바꾸지 않는다.** 바꿀 수 있는 것은 사용자가 정하지 않은 값뿐.
- **전략 (원인 → 다음 시도)**

| 원인 | 전략 |
|---|---|
| 이동 시간 때문에 철수 시한이 너무 이름 | 더 가까운 관측지 (`max_km` 축소, 이미 본 관측지 제외) |
| 해당 관측지만 흐림 | 다른 방향·지역 관측지 |
| 요청 날짜 범위 중 일부 밤만 봤음 | 범위 안의 다른 밤 |
| 달 때문에 시간 부족 (위 전략 소진) | **목표 낮추기**: 달빛 무관 관측(밝은 별·달 관측)으로 대안 제시 — 원래 목표 불충족 사실을 함께 명시 |

- **재사용**: 출몰시각은 `(날짜, 좌표 0.1° 반올림)`, 예보는 `(격자, 발표 시각)`, 길찾기는 `(출발·도착, 출발 시각 시간 단위)` 를 키로 캐시 → 재계획 때 같은 호출을 다시 하지 않음

### 대화 맥락 (F3010)
- **보관**: 병합된 조건(기준·선호·제약), 직전 후보 요약 상위 3개(`candidate_id`, 관측지, 밤, 관측 구간, 충족 여부·사유), 이미 본 관측지 id, 최근 대화 6턴, 마지막 저장 계획 id
- **보관하지 않음**: Tool 원본 응답, API 키, 오류 상세 메시지
- **갱신**: `analyze` 가 "바뀐 조건만" 출력 → 기존 조건에 덮어씀. "같은 날 다른 관측지로" → 날짜 유지, `exclude_ids` 에 이전 관측지 추가
- LangGraph 체크포인터, `thread_id = session_id`

---

## 2.5 실행 기록과 저장 구조 설계

### 이벤트 (F3012)
공통 필드: `event_id`, `session_id`, `run_id`(요청 1건), `seq`, `ts`, `type`, `node`, `payload`

| type | payload |
|---|---|
| `node_start` / `node_end` | 노드 이름, (end) 결과 요약 |
| `llm_decision` | `kind`(intent / plan / response), `decision`, `reason` |
| `tool_call` | tool, args |
| `tool_result` | tool, ok, error.code, `elapsed_ms`, cache_hit, 결과 요약 |
| `judgment` | 후보별 usable 분, 충족 여부, 제외 사유 |
| `replan` | 회차, 원인, 선택 전략(규칙) |
| `run_end` | 최종 상태(answered / asked / limit_reached / error), 총 소요 시간 |

- 메인 Agent 는 `EventBus.publish()` 만 호출하고 구독자를 모른다. 구독자 예외는 버스가 삼킨다 → **로깅 Agent 가 멈춰도 메인 Agent 는 정상 응답**.

### 로깅 Agent (F3013)
- `EventBus` 구독 → 받은 이벤트를 그대로 SQLite `events` 테이블에 **append** (LLM 사용 안 함)
- 저장 실패는 무시하고 표준 오류 로그만 남김

### 저장 구조 (SQLite)
```
plans(id, title, site_name, site_address, site_lat, site_lon, site_url,
      night_date, observe_start, observe_end, depart_at, return_at,
      goal, basis_json, memo, created_at, updated_at)
sessions(session_id, created_at, last_active_at, title)
runs(run_id, session_id, user_message, status, replan_count, started_at, ended_at)
events(id, run_id, session_id, seq, ts, type, node, payload_json)   -- 수정 API 없음
```

### 백엔드 API (F3017)

| 메서드 | 경로 | 설명 |
|---|---|---|
| POST | `/api/chat` | `{session_id?, message}` → `{session_id, run_id, reply, candidates[], status, replan_count, trace[]}` |
| GET | `/api/plans` | 계획 목록 (`?night_date=`) |
| POST | `/api/plans` | 저장 → `{plan, overlaps[]}` |
| GET / PUT / DELETE | `/api/plans/{id}` | 상세 / 수정 / 삭제 |
| GET | `/api/logs` | 세션 목록 |
| GET | `/api/logs/{session_id}` | 세션의 실행 로그(run → events, 순서대로) |
| DELETE | `/api/logs/{session_id}` | 삭제 (**수정 API 없음**) |
| GET | `/api/health` | 키 설정 여부(값은 노출하지 않음) — 키 누락 안내용 |

### 화면 (F3018, F3019) — HTML/CSS/JS
1. **대화**: 왼쪽 대화, 오른쪽 실행 과정 타임라인(노드 → Tool 호출 → 판단, 재계획 지점 강조, 실패 Tool 빨간 표시). 후보 카드에 "저장" 버튼
2. **계획 관리**: 목록(밤 날짜순), 상세·수정·삭제, 저장 시 겹침 경고
3. **실행 로그**: 세션 목록 → 이벤트 순서대로 상세, 삭제

---

## 구현 순서 (예정)

| 일차 | 작업 |
|---|---|
| 1일차 오후 | Tool 5종 + 공통 응답·레지스트리 (F3001~F3004), 관측 가능 시간 계산 모듈 + 단위 확인 |
| 2일차 | LangGraph 메인 Agent (F3005~F3011), 이벤트 버스·로깅 Agent·SQLite (F3012~F3016), FastAPI (F3017), 화면 (F3018~F3019) |
| 3일차 | 심화 기능 1~2개, 대표 시나리오 검증 기록, 문서(요구사항 정의서·Agent 설계·Tool 정의서·API 명세·README) |

### 디렉터리 구조 (예정)
```
backend/app/
  main.py, config.py
  api/        chat.py, plans.py, logs.py
  agent/      graph.py, state.py, nodes/, prompts.py, memory.py
  tools/      base.py, registry.py, dark_windows.py, astro_events.py, sky_forecast.py, sites.py, drive_time.py, kma_grid.py
  domain/     timeline.py   (구간 연산·제약 판단)
  events/     bus.py
  logging_agent/ agent.py
  storage/    db.py, plans.py, runlogs.py
frontend/     index.html, plans.html, logs.html, css/, js/
docs/         planning.md, api_sources.md, verification/
scripts/      check_apis.py
```
