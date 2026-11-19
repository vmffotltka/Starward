# 요구사항 정의서 — 별마중 (Starward, 천체 관측 플래너)

## 1. 도메인과 선택 근거

**서비스**: "이번 주 금·토 밤 별 보러 가고 싶어. 서울 출발, 새벽 2시 전 귀가" 같은 요청에 대해 **달 없는 어두운 시간 × 맑은 하늘 × 실제 이동 시간**을
외부 API 값으로 계산해 관측 계획(관측지, 밤, 관측 시간대, 철수 시한)을 추천·저장한다.

| 도메인 선택 조건 | 근거 |
|---|---|
| 서로 다른 외부 API 3종 이상 | 한국천문연구원 출몰시각·천문현상, 기상청 단기예보, 카카오 로컬, 카카오모빌리티 — **4개 기관 5종**, 1일차 11:43 호출 확인 ([verification/plan_check.md](verification/plan_check.md)) |
| 출처·이용 조건 기록 | [api_sources.md](api_sources.md), RAG 문서 출처·라이선스 [rag_sources.md](rag_sources.md) |
| Tool 결과와 제약을 비교해야 답할 수 있는 요청 | 아래 대표 요청. LLM 만으로는 그날의 월출·월몰·천문박명, 시간별 구름 예보, 출발 시각별 이동 시간을 알 수 없다 |
| 재계획이 의미가 있음 | 불충족 원인(달·이동·날씨·일정)에 따라 다른 날짜 / 더 가까운 관측지 / 목표 낮추기로 대안이 실제로 달라진다 |
| 저장·조회·수정·삭제할 결과물 | 관측 계획 (관측지, 밤 날짜, 관측 시작·종료, 출발·귀가, 목표, 판정 근거) |
| 위험 도메인 여부 | 건강·금융 아님 → 면책 문구 의무 없음. 야간 산간 이동 주의 한 줄 안내 |

### 제약이 있는 대표 요청 (LLM 만으로 답하면 틀리는 점)

| 요청 | 기준 / 선호 / 제약 | LLM 만으로는 |
|---|---|---|
| "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해" | 밤·출발지 / 별 관측 / 귀가 02:00 | 그날 월몰(01:02)과 귀가 이동 시간(40~150분)을 모름 |
| "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어" | 밤·관측지 / — / 체류 04:00 | 달이 지는 시각, 시간별 구름 예보를 모름 |
| "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발" | 현상 날짜 / 유성우 | 올해 극대 시각(12/14 23시)·그날 달 조건, 예보 가능 여부를 모름 |
| "오늘 서울 월몰 몇 시야?" | 장소·날짜 | 그날의 실제 월몰 시각을 모름 |

## 2. 기능적 요구사항

| 번호 | 분류 | 요구사항명 | 이 도메인에서의 상세 | 우선순위 | 구현 | 검증 |
|---|---|---|---|---|---|---|
| F3001 | Tool | Tool 명세 정의 및 등록 | 이름·설명(언제 쓰는가)·Pydantic 입력 스키마·출력·실패 코드, 외부 API 툴 5 / 로컬 서버 API 툴 3 + 로컬 계산 툴 1(볼거리) 구분 등록 | 필수 | `tools/base.py`, `registry.py` | tools_check 26/26 |
| F3002 | Tool | 후보 조회 Tool | `get_dark_windows`: 밤마다 달 없는 어두운 시간 후보 (날짜 기본값 오늘부터 3밤, 기본값·추정 표시). `get_astro_events` 로 유성우 극대일 밤 보충 | 필수 | `tools/dark_windows.py`, `astro_events.py` | tools_check |
| F3003 | Tool | 상세정보 조회 Tool | `get_sky_forecast`: 밤 18~07시 SKY/PTY/POP. 예보 범위 밖 `NO_FORECAST`(판단 보류), 일부만 있으면 추정 표시 | 필수 | `tools/sky_forecast.py` | tools_check |
| F3004 | Tool | 보조 정보 검색 Tool | `search_observation_sites`: 관측지 이름·주소·좌표·링크(카카오 로컬), `get_drive_time`: 출발 시각 기준 이동 시간(카카오모빌리티). 결과 없음 `NO_RESULT`/`NO_ROUTE` | 필수 | `tools/sites.py`, `drive_time.py` | tools_check |
| F3005 | Agent | 사용자 요청 분석 | 의도 5종, 기준(밤·출발지)·선호(관측지·지역·목표·거리)·제약(출발·귀가·체류·최소 관측) 추출, 말하지 않은 값은 비움, 형식은 규칙으로 검사 | 필수 | `nodes/analyze.py`, `conditions.py` | scenarios R1~R8 |
| F3006 | Agent | 작업 계획 수립 | LLM 이 Tool 설명으로 선택 → 규칙 보정, 불필요 Tool 제외, CHAT·되묻기는 계획 건너뜀 | 필수 | `nodes/plan.py` | scenarios R5·R6·R8 |
| F3007 | Agent | Tool 호출 및 결과 통합 | 관측지 좌표 → 출몰시각·예보·길찾기, 현상 날짜 → 밤, 병렬 수행, 실패는 기록 후 계속 | 필수 | `nodes/execute.py` | scenarios R4 |
| F3008 | Agent | 제약 적합성 판단 | 달 없는 어두운 시간 ∩ 철수 시한(실측 귀가 시간) ∩ 하늘 상태, 4단계 판정·원인. 광공해·운영 시간은 만들지 않고 직선거리 대체 기준 명시 | 필수 | `domain/judge.py`, `nodes/judge.py` | test_judge 7/7 |
| F3009 | Agent | 재계획 | 충족 0 → 원인별 규칙 전략, 사용자 명시 값 불변, 결과 재사용(`tool_reused`), 상한 3회 | 필수 | `nodes/judge.py` | scenarios R2·R3·R3b·R3c |
| F3010 | Agent | 대화 맥락 유지 | 바뀐 조건만 갱신, 후보 번호 기억("1번 저장"), 이미 본 관측지 제외("다른 관측지로") | 필수 | `agent/memory.py` | scenarios R7 |
| F3011 | Agent | 최종 응답 생성 | 추천·근거·제외 사유·판단 기준·재계획 이력, 숫자는 계산값, 추천 누락 시 템플릿 대체 | 필수 | `nodes/respond.py` | scenarios |
| F3012 | 로깅 | 실행 이벤트 발행 | 단계 진입·종료, Tool 요청·응답·소요 시간, LLM 판단과 이유. 발행은 구독자와 무관 | 필수 | `events/bus.py`, `nodes/common.py` | api_server_check |
| F3013 | 로깅 | 실행 로그 저장 | 로깅 Agent 가 구독해 세션 단위로 그대로 저장, LLM 미사용, 저장 실패 무시 | 필수 | `logging_agent/agent.py`, `storage/runlogs.py` | api_server_check |
| F3014 | 로깅 | 실행 로그 조회 및 삭제 | 세션 목록·실행 순서 상세·삭제, 수정 API 없음 | 필수 | `api/logs.py` | api_server_check |
| F3015 | 계획 | 계획 저장 및 조회 | 관측지·밤 날짜·관측·출발·귀가·근거·생성 일시, 같은 밤 시간 겹침은 저장 후 알림 | 필수 | `storage/plans.py`, `api/plans.py` | api_server_check |
| F3016 | 계획 | 계획 수정 및 삭제 | 핵심 값 수정(겹침 재확인)·삭제, 화면 즉시 반영 | 필수 | 〃, `frontend/js/plans.js` | api_server_check |
| F3017 | 서버 | 백엔드 API 서버 | FastAPI, 대화·계획·로그 경로 분리, Pydantic 요청·응답, SSE 스트리밍 | 필수 | `backend/app/main.py`, `api/` | api_server_check |
| F3018 | UI | 프론트엔드 화면 | HTML/CSS/JS 대화·계획 관리·실행 로그 화면, API 연동 | 필수 | `frontend/` | 스크린샷 |
| F3019 | UI | 실행 과정 및 상태 표시 | 단계·Tool 이력 실시간 타임라인, 재계획 지점 강조, 처리 중 표시, Tool 실패·키 누락 안내 | 필수 | `frontend/js/timeline.js`, `chat.js` | 스크린샷 |
| F3020 | 로깅 | 이상 징후 판단 | 규칙 판정(반복 호출·재계획 과다·계획 외 호출·응답 없는 호출·응답 불일치, 근거 없으면 판정 불가), 이상일 때만 LLM 진단(판정과 분리), 메인 Agent 참조 | 심화 | `logging_agent/evaluator.py` | logging_eval_check 9/9 |
| F3021 | Agent | Planner·Worker 구조 전환 | 작업 목록·고정 인자, Worker 실패 시에만 LLM, 로깅 Agent 검증 → 재구성, 구조 비교 | 심화 | `nodes/planner.py`, `worker_llm.py` | planner_worker_check 17/17, mode_comparison |
| F3022 | Tool | RAG 검색 Tool | 한국어 위키백과 관측 문서 45개 Chroma 색인, 지식 질문에 선택, 근거 문서·출처 제시, 색인 없으면 `NO_INDEX`. **※ 2회차 Vector DB 는 다른 도메인이라 이 도메인 질문에 쓸 수 없어, 같은 구조(문서 수집 → 분할 → 임베딩 → Chroma)로 천체 관측 문서를 새로 색인함** | 심화 | `tools/astro_guide.py`, `rag/`, `scripts/build_rag_index.py` | rag_check 8/8, deep_vs_base |
| F3023 | Tool | 캘린더 연동 Tool | 일정 조회·등록(plan_id 만), 로컬 구현체 → Google Calendar 교체, 조회 일정을 제약 판단에 반영 | 심화 | `tools/schedule.py`, `calendar_sync/` | calendar_check 12/12 |

### 2.1 확장 요구사항 (명세 2.6 "아이디어를 요구사항에 추가" — 필수·심화 기능을 바꾸지 않고 덧붙인 것)

필수 F3001~F3019 와 심화 F3020~F3023 이 모두 동작한 뒤 추가했다. 확장 기능은 필수 실행 흐름(분석 → 계획 → 실행 → 판단 → 응답)과
세 필수 Tool, 실행 기록 구조를 바꾸지 않으며, 확장을 빼도 필수·심화 검증 결과는 같다.

| 번호 | 분류 | 요구사항명 | 상세 | 우선순위 | 구현 | 검증 |
|---|---|---|---|---|---|---|
| X3001 | Tool | 볼거리 계산 Tool | `get_sky_targets` (로컬 계산 툴, PyEphem): 관측지·관측 구간에 실제로 높이 뜨는 행성·별자리·성단·밝은 별, 가장 높은 시각·방향·고도. 관측 계획은 판단 뒤 `targets` 단계에서 추천 후보에만, 사실 조회는 밤마다. 요청에 천체 이름이 있으면 그 관측 시간에 보이는지 확인 | 확장 | `tools/sky_targets.py`, `nodes/targets.py` | tools_check 26/26 (볼거리 3건) |
| X3002 | Agent | 답변 스트리밍·후속 질문 | 응답 문장을 조각 단위로 화면에 스트리밍(실행 로그에는 남기지 않음), 응답과 병렬로 LLM 후속 질문 생성 → 규칙으로 거름, 실패 시 규칙 제안 | 확장 | `agent/llm.py`, `agent/suggest.py`, `api/chat.py` | scenarios (LLM 호출 수 +1 반영) |
| X3003 | 계획 | 일정 짜기 | 출발지 → 들를 곳 → 관측지 → 들를 곳 → 귀가지, 구간마다 그 시각 출발 실측 이동 시간으로 시간표 계산(관측 시작에서 거꾸로·철수 뒤 앞으로), 지도 표시, 계획에 저장 | 확장 | `api/trips.py`, `frontend/js/trip.js` | 화면 확인 |
| X3004 | UI | 대화 목록 | 대화 저장·다시 열기·삭제·전체 삭제, 대화 맥락도 저장해 서버를 다시 켜도 이어짐 (실행 로그와 별도 저장) | 확장 | `storage/conversations.py`, `api/conversations.py` | api_server_check, 화면 |
| X3005 | UI | 볼거리·천문대·밤하늘 페이지 | 10밤 볼거리(사진·위키백과 설명·천문현상), 주변 천문대 지도·오늘 밤 그곳 하늘, 하늘 시뮬레이터(달빛·박명·광공해·구름으로 맨눈 한계 등급 계산). 모두 플래너 계획 요청으로 이어짐 | 확장 | `api/sky.py`, `api/maps.py`, `frontend/*.html` | 스크린샷 07~12 |
| X3006 | UI | 지도·장소 | 네이버 지도(선택)로 경로 표시, 계획 수정 시 장소 검색·지도에서 고르기, 내 위치 | 확장 | `frontend/js/map.js`, `api/maps.py` | 스크린샷 01·02·11 |

확장 기능의 외부 출처·이용 조건은 [api_sources.md](api_sources.md) 7~11번과 [image_sources.md](image_sources.md) 에 기록했다 (NF3007).

## 3. 비기능적 요구사항

| 번호 | 분류 | 요구사항 | 이 프로젝트의 처리 |
|---|---|---|---|
| NF3001 | 보안 | API 키 관리 | `.env` 환경변수로만 관리(`.gitignore`), 소스·제출물에 키 없음 (커밋마다 검사) |
| NF3002 | 보안 | 화면 노출 제한 | `/api/health` 는 키 설정 여부(bool)만, 오류는 사용자용 메시지만 (예외 핸들러), 화면은 HTML 이스케이프 |
| NF3003 | 안정성 | Tool 실패 처리 | Tool 은 예외 대신 실패 코드, Agent 는 기록 후 계속, LLM 실패 시 규칙 템플릿, 어떤 경우에도 응답 반환 |
| NF3004 | 안정성 | 재계획 상한 | `MAX_REPLAN=3`, 같은 전략 재사용 금지, Worker 재시도 상한 `WORKER_MAX_RETRY=2` |
| NF3005 | 성능 | 응답 시간 | 대표 요청 4~16초(재계획 3회 최악 약 23초), 관측지별 병렬 호출·캐시·결과 재사용, 화면은 SSE 로 진행 상황 실시간 표시 |
| NF3006 | 구조 | 모듈 분리 | `frontend/` ↔ `backend/`, Agent(`agent/nodes/*`)·Tool(`tools/*`)·이벤트·저장소·로깅 Agent 파일 분리 |
| NF3007 | 법·윤리 | 출처와 이용 조건 | [api_sources.md](api_sources.md) (외부 API 11종·오픈 데이터), [rag_sources.md](rag_sources.md) (위키백과 CC BY-SA, 응답에 출처 링크), [image_sources.md](image_sources.md) (사진 저작자·라이선스, 설명 출처) |

## 4. 기획 검증 결과와 설계 변경

상세: [verification/plan_check.md](verification/plan_check.md)

| 검증에서 확인한 사실 | 설계 변경 |
|---|---|
| 카카오 로컬은 이동 시간을 주지 않음, 같은 카카오 키로 미래 운행 길찾기 호출 가능 | 귀가 제약을 역산 기준만이 아니라 **실측 이동 시간**으로 판단하도록 `get_drive_time` 추가 |
| 같은 구간도 출발 시각에 따라 이동 시간이 다름 (낮 81분 / 새벽 70분) | 귀가편은 **철수 예정 시각 출발 기준**으로 조회 (2단계 조회) |
| 천문연은 잘못된 날짜에도 오류 없이 0건 | Tool 안에서 날짜 형식을 먼저 검사 (`INVALID_INPUT`) |
| 그날 월몰이 없는 경우가 있음 | 하루 밤 = 출몰시각 2일치, 빈 값은 '사건 없음'으로 처리 |
| 단기예보 범위는 오늘 ~ +4일 0시, 과거 발표분은 3일 | 범위 밖 `NO_FORECAST`(판단 보류), 끝자락 밤은 일부 예보 추정 표시 |
| 카카오 검색은 좌표를 주면 근처 45건만, 분류에 회사·카페 섞임 | 전국+근처 결과 병합, 천문대 분류만, 직선거리 30km 이상(광공해 대체 기준) |
| 출발지 '서울' 키워드 검색 첫 결과가 '청계천' | 지역명은 카카오 주소 검색으로 먼저 해석 |
| GMS 모델 비교: gpt-5.4 계열은 추론+Tool 호출 시 400 | `gpt-4.1-mini` 채택 |
| 재계획 시 같은 인자로 Tool 을 다시 부름(캐시만 막음) | 같은 실행 안에서는 호출 자체를 생략하고 결과 재사용 (`tool_reused`) |
| 분석 LLM 이 관측지 이름 오타를 몰래 고침 | 분석은 사용자 표기 그대로, 교정은 실패를 근거로 Worker 가 (F3021) |
| "새벽 2시" 해석 | 0~11시는 밤 날짜의 다음 날로 해석 |
