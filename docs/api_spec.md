# API 명세서

- 서버: FastAPI (`uvicorn app.main:app --app-dir backend --port 8000`), 대화형 문서 `http://localhost:8000/docs`
- 형식: JSON (UTF-8). 오류는 `{"detail": "사용자용 메시지"}` — 스택·키 등 오류 상세는 내보내지 않는다 (NF3002).
- 표 부분(`AUTO` 구간)은 `python scripts/gen_docs.py` 로 OpenAPI 스펙에서 생성한다.

## 1. 경로 요약

<!-- AUTO:START -->
| 메서드 | 경로 | 설명 | 요청 본문 | 응답 |
|---|---|---|---|---|
| POST | `/api/chat` | 대화 요청 (한 번에 응답) | ChatRequest | 200 ChatResponse |
| POST | `/api/chat/stream` | 대화 요청 (실행 이벤트를 SSE 로 실시간 전송, 마지막에 result) | ChatRequest | 200 SSE |
| GET | `/api/plans` ?`night_date` | 계획 목록 | - | 200 Plan[] |
| POST | `/api/plans` | 계획 저장 (겹치는 계획 함께 반환) | PlanCreate | 201 PlanSaveResult |
| GET | `/api/plans/{plan_id}` | 계획 상세 | - | 200 Plan |
| PUT | `/api/plans/{plan_id}` | 계획 수정 (겹치는 계획 함께 반환) | PlanUpdate | 200 PlanSaveResult |
| DELETE | `/api/plans/{plan_id}` | 계획 삭제 | - | 200 Deleted |
| GET | `/api/logs` | 세션별 실행 로그 목록 | - | 200 SessionSummary[] |
| DELETE | `/api/logs` | 실행 로그 전체 삭제 (수정은 여전히 불가) | - | 200 object |
| GET | `/api/logs/{session_id}` | 세션 실행 로그 상세 (요청 → 이벤트, 실행 순서) | - | 200 SessionLog |
| DELETE | `/api/logs/{session_id}` | 세션 실행 로그 삭제 | - | 200 Deleted |
| GET | `/api/logs/runs/{run_id}/evaluation` | 실행 1건에 대한 로깅 Agent 판정·진단 (F3020) | - | 200 object |
| POST | `/api/logs/runs/{run_id}/evaluate` | 실행 1건 다시 판정 (규칙 판정 + 이상일 때만 LLM 진단) | - | 200 object |
| GET | `/api/schedule` ?`start`, `days` | 일정 목록 (기간) | - | 200 object |
| POST | `/api/schedule` | 일정 추가 | ScheduleIn | 201 object |
| DELETE | `/api/schedule/{event_id}` | 일정 삭제 | - | 200 Deleted |
| POST | `/api/plans/{plan_id}/calendar` | 저장한 계획을 캘린더에 등록 (register_calendar Tool, plan_id 만 전달) | - | 200 object |
| GET | `/api/sky/tonight` ?`lat`, `lon`, `name` | 오늘 밤 어두운 시간·달·시간별 하늘·볼거리 (천문연 출몰시각 + 기상청 단기예보 + 천체 위치 계산) | - | 200 object |
| GET | `/api/sky/upcoming` ?`lat`, `lon`, `name`, `days` | 오늘부터 며칠 밤 동안 볼 수 있는 천체 (밤별 가장 높이 뜨는 시각·방향, 달 밝기) — 볼거리 가이드 | - | 200 object |
| GET | `/api/sky/sim` ?`lat`, `lon`, `date`, `name` | 하늘 시뮬레이터 자료 — 그 장소·그 밤의 해·달·행성 위치(30분 간격), 박명, 시간별 구름 예보 | - | 200 object |
| GET | `/api/sky/events` ?`months` | 이번 달·다음 달 천문현상 (유성우 극대·행성 근접·삭망 등, 한국천문연구원 천문현상) | - | 200 object |
| GET | `/api/geo/region` ?`lat`, `lon` | 좌표 -> 지역 이름 (브라우저 '내 위치'를 출발지로 쓸 때, 카카오 로컬) | - | 200 object |
| GET | `/api/client-config` | 화면 설정 (네이버 지도 Client ID — 브라우저에서 쓰는 공개 키, 도메인으로 제한됨) | - | 200 object |
| GET | `/api/route` ?`from_lat`, `from_lon`, `to_lat`, `to_lon` | 출발지 → 관측지 자동차 경로 선 (카카오모빌리티, 지금 출발 기준) | - | 200 object |
| GET | `/api/observatories` ?`lat`, `lon`, `q`, `max_km` | 주변 천문대 찾기 (카카오 로컬 '천문대' 분류, 기준 위치에서 직선거리순) | - | 200 object |
| GET | `/api/places` ?`q` | 장소 검색 (계획의 관측지를 지도에서 바꿀 때, 카카오 로컬) | - | 200 [] |
| GET | `/api/conversations` ?`limit` | 대화 목록 (최근 순) | - | 200 [] |
| DELETE | `/api/conversations` | 대화 전체 삭제 (대화 맥락 포함. 저장한 계획·실행 로그는 그대로) | - | 200 object |
| GET | `/api/conversations/{session_id}` | 대화 다시 보기 (요청과 응답 요약) | - | 200 object |
| DELETE | `/api/conversations/{session_id}` | 대화 삭제 (대화 맥락도 함께 지움. 실행 로그는 실행 기록 화면에서 따로 삭제) | - | 200 object |
| POST | `/api/trip` | 일정 시간표 계산 (출발지 → 경유지 → 관측지 → 경유지 → 귀가지) | TripRequest | 200 object |
| GET | `/api/health` | 서버 상태와 API 키 설정 여부 (값은 노출 안 함) | - | 200 Health |
| GET | `/api/tools` | 등록된 Tool 명세 (이름·설명·입력 스키마) | - | 200 [] |

### 스키마

- **ChatRequest**: `session_id`: string / null, `message`*: string
- **ChatResponse**: `session_id`*: string, `run_id`*: string, `intent`: string / null, `status`: string / null, `reply`*: string / null, `conditions`: object, `plan`: object[], `candidates`: object[], `replan_count`: integer, `replan_history`: object[], `saved_plan`: object / null, `overlaps`: object[], `errors`: object[], `agent_mode`: string / null, `task_list`: object[], `suggestions`: string[], `sky_targets`: object[], `metrics`: object, `trace`: object[]
- **Deleted**: `deleted`*: boolean
- **Event**: `event_id`*: string, `session_id`*: string, `run_id`*: string, `seq`*: integer, `ts`*: string, `type`*: string, `node`: string / null, `payload`: object
- **Health**: `ok`*: boolean, `keys`*: object, `missing_keys`*: string[], `model`*: string, `agent_mode`*: string, `logging_agent`*: object
- **Overlap**: `id`*: integer, `title`*: string, `span`*: string[]
- **Plan**: `title`: string / null, `site_name`: string / null, `site_address`: string / null, `site_lat`: number / null, `site_lon`: number / null, `site_url`: string / null, `night_date`: string / null, `observe_start`: string / null, `observe_end`: string / null, `depart_at`: string / null, `return_at`: string / null, `goal`: string / null, `status`: string / null, `basis`: object / null, `memo`: string / null, `id`*: integer, `created_at`*: string, `updated_at`*: string
- **PlanCreate**: `title`: string / null, `site_name`*: string, `site_address`: string / null, `site_lat`: number / null, `site_lon`: number / null, `site_url`: string / null, `night_date`*: string, `observe_start`*: string, `observe_end`*: string, `depart_at`: string / null, `return_at`: string / null, `goal`: string / null, `status`: string / null, `basis`: object / null, `memo`: string / null
- **PlanSaveResult**: `plan`*: object, `overlaps`: object[]
- **PlanUpdate**: `title`: string / null, `site_name`: string / null, `site_address`: string / null, `site_lat`: number / null, `site_lon`: number / null, `site_url`: string / null, `night_date`: string / null, `observe_start`: string / null, `observe_end`: string / null, `depart_at`: string / null, `return_at`: string / null, `goal`: string / null, `status`: string / null, `basis`: object / null, `memo`: string / null
- **Run**: `run_id`*: string, `session_id`*: string, `user_message`: string / null, `status`: string / null, `replan_count`: integer, `started_at`*: string, `ended_at`: string / null, `events`: object[], `evaluation`: object / null
- **ScheduleIn**: `title`*: string, `start`*: string, `end`*: string, `location`: string / null
- **SessionLog**: `session_id`*: string, `title`: string / null, `created_at`*: string, `last_active_at`*: string, `runs`: object[]
- **SessionSummary**: `session_id`*: string, `title`: string / null, `created_at`*: string, `last_active_at`*: string, `run_count`: integer, `replan_total`: integer, `event_count`: integer
- **Stop**: `kind`*: "start" / "via" / "site" / "end", `name`*: string, `lat`*: number, `lon`*: number, `stay_min`: integer, `address`: string / null
- **TripRequest**: `stops`*: object[], `observe`*: string[], `leave_at`: string / null
<!-- AUTO:END -->

## 2. 대화 (F3017)

### `POST /api/chat`

```json
// 요청
{"session_id": null, "message": "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해"}
// 응답 (요약)
{"session_id": "71b9204dccb7", "run_id": "a1b2c3d4e5f6", "intent": "PLAN", "status": "answered",
 "reply": "원래 목표(별 관측)로는 ... 목표를 낮춰 다시 찾은 결과 ...",
 "conditions": {"기준": {"nights": ["2026-11-18", "2026-11-19"], "origin": "서울"}, "선호": {"goal": "stars"}, "제약": {"return_by": "02:00"}},
 "plan": [{"tool": "search_observation_sites", "purpose": "관측지 후보 찾기"}, ...],
 "candidates": [{"no": 1, "candidate_id": "25682793@2026-11-19#1", "round": 1, "night": "2026-11-19", "status": "ok",
                 "status_label": "충족", "observe": ["2026-11-19T18:50", "2026-11-20T01:20"], "observe_minutes": 390,
                 "leave_by": "2026-11-20T01:20", "travel": {"back_min": 40}, "site": {"name": "...", "url": "..."},
                 "weather": {"summary": "18~07시 맑음"}, "moon_up": [...], "reasons": [], "notes": []}, ...],
 "replan_count": 1,
 "replan_history": [{"round": 1, "cause": "moon", "cause_label": "달빛", "strategy": "lower_goal", "strategy_label": "목표 낮추기 ..."}],
 "errors": [], "agent_mode": "single", "task_list": [],
 "metrics": {"elapsed_ms": 14803, "llm_calls": 3, "tool_calls": 27, "llm_calls_by_node": {"analyze": 1, "plan": 1, "respond": 1}},
 "trace": [{"seq": 1, "type": "run_start", ...}, ...]}
```

- `status`: `answered`(충족 후보 있음) · `partial`(조건부 추천) · `asked`(되묻기) · `limit_reached`(재계획 상한) · `exhausted`(바꿀 조건 없음) · `saved` · `chat` · `error`
- `candidates[].no`: 추천 번호. "1번 저장해줘" 의 번호와 같다. 제외 후보는 `no=null` + `reasons`.

### `POST /api/chat/stream` (Server-Sent Events)

요청은 `/api/chat` 과 같다. 응답 스트림:

```
event: session   data: {"session_id": "..."}
event: trace     data: {실행 이벤트 1건}          ← 발생할 때마다 (화면의 실행 과정 실시간 표시)
event: result    data: {/api/chat 응답, trace 는 빈 배열}
```

## 3. 계획 관리 (F3015, F3016)

```json
// POST /api/plans  요청
{"site_name": "별마로천문대", "night_date": "2026-11-18", "observe_start": "2026-11-19T00:57", "observe_end": "2026-11-19T04:00",
 "depart_at": null, "return_at": null, "goal": "stars", "status": "ok", "memo": null}
// 201 응답 — 같은 밤에 시간이 겹치는 계획이 있으면 저장은 하고 overlaps 로 알림
{"plan": {"id": 3, "title": "별마로천문대 2026-11-18 관측", ..., "created_at": "2026-11-18T12:41:03", "updated_at": "..."},
 "overlaps": [{"id": 2, "title": "...", "span": ["2026-11-18T21:00", "2026-11-18T23:00"]}]}
```

- 겹침 구간 = `[depart_at 없으면 observe_start, return_at 없으면 observe_end)` 이 같은 `night_date` 안에서 겹치는 경우
- `PUT /api/plans/{id}` 는 바꿀 필드만 보낸다. 응답 형식은 저장과 같다 (겹침 다시 확인).
- 검증 오류 422: `{"detail": "관측 종료 시각이 시작 시각보다 빠릅니다"}`

## 4. 실행 로그 (F3014) · 로깅 Agent 판정 (F3020)

- `GET /api/logs` → 세션 목록 (`run_count`, `replan_total`, `event_count`)
- `GET /api/logs/{session_id}` → `runs[]` (요청 단위) → `events[]` (실행 순서, `seq`) + `evaluation` (판정·진단)
- `DELETE /api/logs/{session_id}` → 삭제. **수정 API 는 두지 않는다** (PUT/PATCH 는 405).
- `GET /api/logs/runs/{run_id}/evaluation`, `POST /api/logs/runs/{run_id}/evaluate`

이벤트 형식:
```json
{"event_id": "...", "session_id": "...", "run_id": "...", "seq": 15, "ts": "2026-11-18T12:33:10.123",
 "type": "tool_result", "node": "execute",
 "payload": {"tool": "get_dark_windows", "ok": true, "elapsed_ms": 789, "api_calls": 2, "cache_hits": 0, "data": {...}, "round": 0}}
```

이벤트 종류: `run_start`, `run_end`, `node_start`, `node_end`, `llm_call`, `llm_decision`(의도·계획 판단과 이유), `plan_corrected`,
`tool_call`, `tool_result`, `tool_reused`, `judgment`, `replan`, `replan_stop`, `llm_output_rejected`, `origin_resolved`,
`plan_saved`, `evaluation_referenced`, (Planner·Worker) `task_list`, `worker_decision`, `escalation`, `worker_report`, `verification`, `planner_decision`

## 5. 일정 (F3023)

- `GET /api/schedule?start=YYYY-MM-DD&days=14` → `{"provider": "local"|"google", "events": [{id, title, start, end, location, provider, link, plan_id}]}`
- `POST /api/schedule` `{"title", "start", "end", "location"}` → 일정 1건
- `DELETE /api/schedule/{event_id}`
- `POST /api/plans/{plan_id}/calendar` → `register_calendar` Tool 호출 (plan_id 만 전달, 제목·시각은 저장소에서 읽음)

## 6. 상태

- `GET /api/health` → `{"ok", "keys": {"DATA_GO_KR_KEY": true, ...}, "missing_keys": [], "model", "agent_mode", "logging_agent": {...}}` (키 값은 노출하지 않음)
- `GET /api/tools` → 등록된 Tool 명세
