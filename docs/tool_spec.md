# Tool 정의서

> 표 부분(`AUTO` 구간)은 `python scripts/gen_docs.py` 로 코드(레지스트리·Pydantic 스키마)에서 생성한다.

## 1. 구성

| 구분 | Tool | 요구사항 |
|---|---|---|
| 외부 API 툴 (필수) | `search_observation_sites` (카카오 로컬), `get_dark_windows` (천문연 출몰시각), `get_astro_events` (천문연 천문현상), `get_sky_forecast` (기상청 단기예보), `get_drive_time` (카카오모빌리티) | F3001 ~ F3004 |
| 로컬 서버 API 툴 (심화) | `search_astro_guide` (RAG), `get_schedule`, `register_calendar` (일정 저장소: 로컬/Google) | F3022, F3023 |
| 로컬 계산 툴 (확장) | `get_sky_targets` — 관측지·관측 구간에 실제로 보이는 행성·밝은 별·별자리·성단/성운 (PyEphem, 외부 호출 없음) | F3001 확장 |

`get_sky_targets` 사용 위치: 관측 계획(PLAN)은 판단이 끝난 뒤 `targets` 단계에서 추천 후보(최대 3곳)의 관측 구간으로,
사실 조회(FACT, 예: "오늘 밤 서울에서 볼 수 있는 별자리")는 `execute` 에서 밤마다 어두운 시간으로 호출한다.
계획 단계 규칙: 관측 계획이면 항상 추가, 이 Tool 이 있으면 관측 구간을 얻기 위해 `get_dark_windows` 도 추가.

Tool 로 두지 않은 것 (모델 판단이 필요 없거나 사용자가 정한 값을 다루는 작업 — 실행 흐름이 직접 수행):
위경도 → 기상청 격자 변환, 출발지 이름 → 좌표, 관측 가능 시간 계산(구간 연산), 제약 판단, 재계획 전략 선택, 계획 저장.

## 2. 공통 응답 형식

```json
// 성공
{"ok": true, "data": {...},
 "meta": {"tool": "get_sky_forecast", "source": "기상청 단기예보 조회서비스", "elapsed_ms": 1201,
          "api_calls": 1, "cache_hits": 0, "estimated": false, "estimate_note": null, ...}}
// 실패
{"ok": false, "error": {"code": "NO_FORECAST", "message": "2026-12-14 밤은 단기예보 범위(...) 밖이라 날씨를 확인할 수 없습니다"},
 "meta": {...}}
```

- Tool 안의 어떤 예외도 밖으로 나가지 않는다. `Tool.run()` 이 입력 검증(Pydantic) → 실행 → 예외를 실패 코드로 변환한다.
- 입력 검증 실패: 필수 인자 누락은 `MISSING_ARG`, 형식·범위 오류는 `INVALID_INPUT`.
- `meta.estimated` / `estimate_note`: 요청한 기준과 실제 조회 기준이 다를 때 (날짜 기본값 적용, 예보 일부만 존재, 지난 출발 시각 → 지금 기준).
- 오류 메시지에는 API 키·원본 응답을 넣지 않는다 (NF3002).

## 3. Tool 간 값 전달

```
(출발지 이름) ──resolve_place──▶ origin.lat/lon ─┐
search_observation_sites ─ sites[].lat/lon ──────┼─▶ get_dark_windows ─ nights[].windows / date ─┬─▶ get_sky_forecast(date)
get_astro_events ─ 극대일 밤 ─▶ dates ────────────┘                                             ├─▶ get_drive_time(depart_at = 철수 예정 시각)
                                                                                               └─▶ get_schedule(date)
save(계획 저장) ─ plan_id ─▶ register_calendar(plan_id)
```

## 4. Tool 상세

<!-- AUTO:START -->
### `search_observation_sites` — F3004 (외부 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 관측 장소를 정하지 않았을 때 출발지 근처의 천문대·관측지 후보를 찾거나, 사용자가 말한 특정 장소의 위치(좌표)·주소·링크가 필요할 때 호출한다. 결과의 lat/lon 은 다른 Tool 의 입력으로 쓴다.
- **출처**: 카카오 로컬 키워드 검색
- **출력 (`data`)**: sites[]: site_id, name, address, lat, lon, url, category, distance_km

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `query` | string |  | "천문대" | 검색어. 관측지를 정하지 않았으면 '천문대', 특정 장소면 그 이름 (예: '별마로천문대') |
| `origin_lat` | number / null |  | null | 출발지 위도. 주면 가까운 순으로 정렬 |
| `origin_lon` | number / null |  | null | 출발지 경도 |
| `min_km` | number / null |  | null | 출발지로부터 최소 직선거리(km). 도심 불빛을 피해야 하는 관측(은하수·유성우)이면 지정 |
| `max_km` | number / null |  | null | 출발지로부터 최대 직선거리(km) |
| `observatory_only` | boolean |  | true | 카카오 분류가 '천문대'인 곳만. 천문대가 아닌 특정 장소를 찾을 때는 false |
| `exclude_ids` | string[] |  |  | 이미 본 관측지 site_id (재계획 시 제외) |
| `size` | integer |  | 5 | 돌려줄 관측지 수 |

### `get_dark_windows` — F3002 (외부 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 관측할 밤 날짜(또는 범위)와 위치 좌표가 정해졌을 때, 각 밤에 하늘이 완전히 어둡고(천문박명 이후) 달이 없는 시간대 후보를 구해야 하면 호출한다. 월출·월몰 시각을 물을 때도 쓴다. 날씨(구름)는 알려주지 않는다.
- **출처**: 한국천문연구원 출몰시각 정보 (공공데이터포털)
- **출력 (`data`)**: nights[]: night_id, dark_start/end, moon_up[], windows[](달 없는 어두운 구간), window_minutes, longest_minutes, sun_moon{}

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `lat` | number | O |  | 관측 위치 위도 (관측지 검색 결과의 lat) |
| `lon` | number | O |  | 관측 위치 경도 (관측지 검색 결과의 lon) |
| `dates` | string[] / null |  | null | 밤 날짜 목록 YYYY-MM-DD. 각 날짜는 그날 저녁~다음날 새벽을 뜻함. 생략하면 오늘부터 3밤 |
| `moon_policy` | "avoid" / "ignore" |  | "avoid" | avoid: 달이 떠 있는 시간 제외(은하수·유성우·별 관측) / ignore: 달빛 무관(달·밝은 별) |

### `get_astro_events` — F3002 (보충) (외부 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 사용자가 유성우·행성 근접·합삭 같은 천문 현상을 보고 싶어 하거나 '이번 달 볼 만한 현상'을 물을 때, 또는 날짜를 정하지 않아 현상이 있는 밤을 후보에 넣어야 할 때 호출한다.
- **출처**: 한국천문연구원 천문현상 정보 (공공데이터포털)
- **출력 (`data`)**: notes[](월간 설명), events[]: date, time, name

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `year` | integer / null |  | null | 연도. 생략하면 올해 |
| `month` | integer / null |  | null | 월. 생략하면 이번 달 |
| `keyword` | string / null |  | null | 현상 이름으로 거르기 (예: '유성우', '쌍둥이자리') |

### `get_sky_forecast` — F3003 (외부 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 후보 밤과 관측지 좌표가 정해진 뒤, 그 밤 시간대(18시~다음날 07시)에 구름·비 때문에 관측이 막히는지 판단해야 할 때 호출한다. 오늘부터 약 4일 뒤까지만 예보가 있으며, 그 밖이면 NO_FORECAST 를 돌려준다.
- **출처**: 기상청 단기예보 조회서비스 (공공데이터포털)
- **출력 (`data`)**: hours[]: at, sky(1맑음/3구름많음/4흐림), pty, pop, state(clear/partly/cloudy/rain); covered; meta.partial/estimated

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `lat` | number | O |  | 관측지 위도 |
| `lon` | number | O |  | 관측지 경도 |
| `date` | string | O |  | 밤 날짜 YYYY-MM-DD (그날 18시 ~ 다음날 07시를 조회) |

### `get_drive_time` — F3004 (보조) (외부 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 출발지와 관측지가 정해졌고 귀가 시각이나 출발 시각 제약이 있을 때, 그 시각에 출발하면 자동차로 얼마나 걸리는지 확인해야 하면 호출한다. 귀가편은 depart_at 에 철수 예정 시각을 넣는다.
- **출처**: 카카오모빌리티 미래 운행 정보 길찾기
- **출력 (`data`)**: duration_min, distance_km, depart_at, arrive_at; meta.estimated/estimate_note

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `from_lat` | number | O |  | 출발 위도 |
| `from_lon` | number | O |  | 출발 경도 |
| `to_lat` | number | O |  | 도착 위도 |
| `to_lon` | number | O |  | 도착 경도 |
| `depart_at` | string / null |  | null | 출발 예정 시각 YYYY-MM-DDTHH:MM. 귀가편이면 철수 예정 시각. 생략하면 지금 |

### `search_astro_guide` — F3022 (로컬 서버 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 외부 API 로 확인할 수 없는 천체·관측 지식을 물을 때 호출한다. 예: 유성우가 생기는 원리, 은하수·성운·행성 설명, 광공해·박명·시상 같은 관측 조건의 뜻, 쌍안경·망원경·천체사진 등 관측 요령. 날짜별 시각·날씨·위치는 다른 Tool 을 쓴다.
- **출처**: 천체 관측 지식 Vector DB (한국어 위키백과, Chroma)
- **출력 (`data`)**: hits[]: title, url, text(근거 문단), score; 색인 없으면 NO_INDEX

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `query` | string | O |  | 찾을 내용 (사용자 질문 그대로 또는 핵심어) |
| `k` | integer |  | 4 | 가져올 근거 문단 수 |

### `get_sky_targets` — F3001 확장 · 관측 대상 (로컬 서버 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 관측지 좌표와 관측 시간대(start~end)에 하늘에서 실제로 볼 수 있는 행성·밝은 별·별자리·성단·성운을 계산한다. '오늘 밤 뭐 볼 수 있어?', '어떤 별자리가 보여?' 같은 질문, 관측 계획의 볼거리 안내에 쓴다. 가장 높이 뜨는 시각·방향·고도와 맨눈/쌍안경/망원경 구분을 준다.
- **출처**: 천체 위치 계산 (PyEphem, 로컬)
- **출력 (`data`)**: targets[]: name, kind(planet/deep_sky/constellation/star/moon), how(맨눈/쌍안경/망원경), best_at, alt, dir, visible[], note; moon{illumination, up}

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `lat` | number | O |  | 위도 (관측지) |
| `lon` | number | O |  | 경도 (관측지) |
| `start` | string | O |  | 관측 시작 (KST, YYYY-MM-DDTHH:MM) |
| `end` | string | O |  | 관측 끝 (KST, YYYY-MM-DDTHH:MM) |
| `limit` | integer |  | 8 | 돌려줄 대상 수 |

### `get_schedule` — F3023 (로컬 서버 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 관측할 밤에 사용자의 다른 일정(약속·업무)이 있는지 확인해야 할 때, 또는 사용자가 그날 밤 일정을 물을 때 호출한다.
- **출처**: 일정 저장소 (로컬 / Google Calendar)
- **출력 (`data`)**: events[]: id, title, start, end, location, provider, link; window

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `date` | string | O |  | 밤 날짜 YYYY-MM-DD (그날 17시 ~ 다음날 09시의 일정을 조회) |

### `register_calendar` — F3023 (로컬 서버 API 툴)

- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: 사용자가 저장한 관측 계획을 캘린더에 등록해 달라고 할 때 호출한다. 계획 식별자(plan_id)만 받는다.
- **출처**: 일정 저장소 (로컬 / Google Calendar)
- **출력 (`data`)**: plan_id, event{id, title, start, end, link}

| 입력 | 타입 | 필수 | 기본값 | 설명 |
|---|---|---|---|---|
| `plan_id` | integer | O |  | 저장된 관측 계획의 식별자 |

### 실패 코드 (모든 Tool 공통)

| 코드 | 의미 | 재계획 대상 |
|---|---|---|
| `NO_API_KEY` | API 키가 설정되지 않음 | X |
| `AUTH_ERROR` | API 키 인증 실패 | X |
| `RATE_LIMIT` | 호출 한도 초과 | X |
| `INVALID_INPUT` | 입력 형식·범위 오류 | X |
| `MISSING_ARG` | 필수 입력 누락 | X |
| `NO_RESULT` | 조회 결과 없음 | O |
| `NO_FORECAST` | 예보 범위 밖 | X |
| `NO_ROUTE` | 경로 없음 | O |
| `NO_INDEX` | RAG 색인 없음 | X |
| `NO_CALENDAR_AUTH` | 캘린더 계정 연결 필요 | X |
| `NETWORK_ERROR` | 네트워크 오류 | X |
| `API_ERROR` | 외부 API 기타 오류 | X |
<!-- AUTO:END -->

## 5. 실패 케이스와 처리

| 실패 | 실제 응답 (기획 검증에서 확인) | Tool 처리 | Agent 처리 |
|---|---|---|---|
| 키 없음 / 인증 실패 | 환경변수 없음, data.go.kr `SERVICE_KEY_IS_NOT_REGISTERED_ERROR`, 카카오 401 | `NO_API_KEY` / `AUTH_ERROR` | 재계획 없이 즉시 안내 (화면에 설정 안내) |
| 결과 없음 | 카카오 `documents: []`, 천문연 `00` + 0건 | `NO_RESULT` | 단일: 재계획(관측지 범위 확대). Planner·Worker: Worker 가 인자 고쳐 재시도 → 실패 시 Planner 에 보고 |
| 잘못된 날짜 | 천문연은 오류 없이 0건으로 응답 | Tool 안에서 날짜 형식을 먼저 검사해 `INVALID_INPUT` | 되묻기 |
| 예보 범위 밖 | 기상청 예보는 오늘 ~ +4일 0시 | `NO_FORECAST` (+ `forecast_range`) | 날씨 판단 보류, '날씨 미확인(추정)'으로 조건부 추천 |
| 예보 일부만 | 밤 18~07시 중 일부만 존재 | 성공 + `meta.partial/estimated` | 예보 없는 시간은 판단하지 않음 |
| 그날 월몰 없음 | 출몰시각 `moonset` 빈 값 | 오류 아님 (다음 날 값으로 구간 계산) | — |
| 경로 없음 | 카카오모빌리티 `result_code=103` | `NO_ROUTE` | 해당 후보 불충족(경로) → 다른 관측지 |
| 색인 없음 | Chroma 컬렉션 없음 | `NO_INDEX` | "아직 자료를 모으지 못했다" 응답 |
| 캘린더 미연결 | Google token 없음 | `NO_CALENDAR_AUTH` | 연결 안내 |
| 네트워크·기타 | 타임아웃 등 | `NETWORK_ERROR` / `API_ERROR` | 사유 기록 후 다음 단계 계속 (NF3003) |

## 6. 등록과 확장 방법

1. `backend/app/tools/<name>.py` 에 입력 스키마(`pydantic.BaseModel`, 각 필드에 `description`)와 실행 함수
   `run(args, stats) -> ok(...)` 를 만든다. 실패는 `raise ToolError(code, message)`.
2. 같은 파일에 `TOOL = Tool(name=..., description="언제 쓰는가", kind="external"|"local", args_model=Args, func=run, source=..., requirement=...)`.
3. `backend/app/tools/registry.py` 의 `_TOOLS` 에 추가 → Agent 에는 `registry.specs()` 로 이름·설명·입력 스키마만 전달된다.
4. 외부 응답 캐시가 필요하면 `cache.get_or_fetch(key, fetch, stats)` (재계획 때 재사용, 실패는 캐시하지 않음).
5. 실행 흐름에서 쓰려면 `agent/nodes/common.py` 의 `TOOL_ORDER`·`TOOL_PURPOSE` 와 `execute.py` 의 인자 채우기에 추가.
6. `python scripts/verify_tools.py` 로 정상·실패 호출 확인, `python scripts/gen_docs.py` 로 이 문서 갱신.
