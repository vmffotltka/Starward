# ✦ 별마중 Starward — 천체 관측 플래너

> 별을 마중 나가는 밤을 계획합니다. SSAFY AI 코어 프로젝트 3회차 · Agent 기반 도메인 플래너 서비스

## 제출물

명세 6장 '프로젝트 결과'의 산출물 순서대로 정리했습니다.

| # | 산출물 | 위치 | 담긴 내용 |
|---|---|---|---|
| 1 | 요구사항 정의서 | [docs/requirements.md](docs/requirements.md) | 도메인과 선택 근거(외부 API·제약 요청·저장 결과물), 요구사항 표 F3001~F3023 · NF3001~NF3007 · 확장 X3001~X3006, 기획 검증 결과와 설계 변경 ([기획](docs/planning.md), [기획 검증 기록](docs/verification/plan_check.md)) |
| 1-1 | 요구사항별 구현 | [아래 2장](#2-요구사항별-구현과-화면) · [docs/implementation.md](docs/implementation.md) | 요구사항마다 구현 방법·소스 위치·증빙 화면, 주요 코드 발췌(실제 소스에서 자동 추출) |
| 2 | Agent 설계 문서 | [docs/agent_design.md](docs/agent_design.md) | 실행 단계와 단계별 입출력, 계획·재계획 조건, 메인 Agent ↔ 로깅 Agent 이벤트 흐름, 대화 맥락 보관 범위, Planner·Worker 역할과 Agent별 LLM 호출 조건 ([그래프 구조](docs/verification/agent_graph.md)) |
| 3 | Tool 정의서 | [docs/tool_spec.md](docs/tool_spec.md) | Tool별 이름·설명·입력·출력, 실패 코드와 처리, 등록·확장 방법 |
| 4 | API 명세서 | [docs/api_spec.md](docs/api_spec.md) | 백엔드 경로와 요청·응답 형식 (대화·계획·실행 로그 포함), 실행 중 `http://localhost:8000/docs` |
| 5 | 검증 결과 | [docs/verification/README.md](docs/verification/README.md) | 4장 항목별 결과·화면, 대표 시나리오 10건(기대와 실제의 차이), 제출 전 점검 목록 |
| | └ 실행 로그 샘플 | [docs/verification/sample_run_log.md](docs/verification/sample_run_log.md) | 대표 요청 1건 전체 실행 로그 + 재계획이 일어난 사례 |
| | └ 구조 비교 | [mode_comparison.md](docs/verification/mode_comparison.md), [deep_vs_base.md](docs/verification/deep_vs_base.md) | 단일 vs Planner·Worker(재계획 횟수·LLM 호출 수·응답 시간, Worker LLM 켬/끔), 심화 vs 기본 |
| | └ 스크린샷 | [docs/screenshots/](docs/screenshots/) | 화면 13장 (`scripts/capture_screens.py` 로 다시 생성 가능) |
| 6 | 셀프 체크리스트 | `docs/self_checklist.md` | 3일차 오후 제공되는 체크리스트로 점검 후 추가 예정 |
| 7 | 구현 소스코드 | [backend/](backend/), [frontend/](frontend/), [scripts/](scripts/) | FastAPI 백엔드·Agent·Tool·심화 기능, HTML/CSS/JS 화면, 검증 스크립트 |
| 8 | README.md | 이 문서 | 개요·실행 방법·기능(필수/심화/확장)·API 키 발급·외부 API 출처와 이용 조건 |

외부 API 출처·호출 한도·약관 상세는 [docs/api_sources.md](docs/api_sources.md), 지식 문서·사진 출처는 [rag_sources.md](docs/rag_sources.md) · [image_sources.md](docs/image_sources.md) (NF3007).

## 개요

"이번 주 금요일이나 토요일 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전엔 귀가" 같은 요청에 대해
**달 없는 어두운 시간 × 맑은 하늘 × 실제 이동 시간**을 외부 API 값으로 계산해서 관측 계획을 추천하고 저장하는 Agent 서비스입니다.
조건을 만족하는 후보가 없으면 원인(달빛·이동 시간·날씨·일정)에 따라 다른 날짜, 더 가까운 관측지, 목표 낮추기로 **재계획**합니다.

![플래너 화면](docs/screenshots/01_chat_result.png)

**LLM 만으로 답하면 틀리는 이유**: 그날의 월출·월몰·천문박명 시각, 시간별 구름 예보, 출발 시각별 실제 이동 시간을 LLM 은 모릅니다.

## 화면 둘러보기

홈에서 시작해 상단 메뉴로 이동합니다. 어느 화면에서든 "계획 짜기"를 누르면 플래너로 이어집니다.

<table>
<tr>
<td width="25%"><a href="docs/screenshots/00_home.png"><img src="docs/screenshots/00_home.png" alt="홈"></a><br><b>홈</b> <code>index.html</code><br><sub>오늘 밤 하늘(어두운 시간·달·구름·볼거리), 이번 주 밤하늘 가이드, 예시 질문</sub></td>
<td width="25%"><a href="docs/screenshots/01_chat_result.png"><img src="docs/screenshots/01_chat_result.png" alt="플래너"></a><br><b>플래너</b> <code>chat.html</code><br><sub>대화로 관측 계획 요청 → 추천 카드(일정·하늘·볼거리)와 Agent 실행 과정</sub></td>
<td width="25%"><a href="docs/screenshots/02_plans.png"><img src="docs/screenshots/02_plans.png" alt="내 계획"></a><br><b>내 계획</b> <code>plans.html</code><br><sub>저장한 계획 보기·수정·삭제, 일정 짜기, 캘린더 등록, 내 일정</sub></td>
<td width="25%"><a href="docs/screenshots/03_logs.png"><img src="docs/screenshots/03_logs.png" alt="실행 기록"></a><br><b>실행 기록</b> <code>logs.html</code><br><sub>요청별 실행 흐름·Tool 호출·로깅 Agent 판정 (수정 불가, 삭제만)</sub></td>
</tr>
<tr>
<td><a href="docs/screenshots/10_guide_page.png"><img src="docs/screenshots/10_guide_page.png" alt="볼거리"></a><br><b>볼거리</b> <code>guide.html</code><br><sub>앞으로 10밤 볼 수 있는 행성·성단·별자리, 천문현상 → 보러 가기</sub></td>
<td><a href="docs/screenshots/11_observatories.png"><img src="docs/screenshots/11_observatories.png" alt="천문대"></a><br><b>천문대</b> <code>observatories.html</code><br><sub>주변 천문대 지도 → 오늘 밤 그곳 하늘·이동 시간 → 계획 짜기</sub></td>
<td><a href="docs/screenshots/12_sky_page.png"><img src="docs/screenshots/12_sky_page.png" alt="밤하늘"></a><br><b>밤하늘</b> <code>sky.html</code><br><sub>그 장소·그 밤에 실제로 보이는 하늘 미리 보기 (시간 재생)</sub></td>
<td><sub><b>필수 화면</b>: 플래너 · 내 계획 · 실행 기록<br><b>확장 화면</b>: 홈 · 볼거리 · 천문대 · 밤하늘<br><br>요구사항별 화면은 <a href="#2-요구사항별-구현과-화면">2장</a></sub></td>
</tr>
</table>

## 1. 기능

### 필수 (F3001 ~ F3019)

| 영역 | 기능 |
|---|---|
| Tool | 외부 API 툴 5종 — 관측지 검색(카카오 로컬), 어두운 시간(천문연 출몰시각), 천문현상(천문연), 단기예보(기상청), 이동 시간(카카오모빌리티). 공통 응답 형식·실패 코드, 레지스트리 등록 |
| 메인 Agent | LangGraph `analyze → plan → execute → judge → (replan) → respond`. 조건 추출(기준·선호·제약), Tool 선택(LLM)+규칙 보정, 앞 결과로 다음 인자 채움, 계산식 판정(충족/부분 충족/날씨 미확인/불충족), 원인별 재계획(상한 3), 대화 맥락 |
| 로깅 | 이벤트 버스로 실행 이벤트 발행(단계·Tool·LLM 판단과 이유), 로깅 서브 Agent 가 LLM 없이 세션 단위 저장, 조회·삭제(수정 불가) |
| 계획 | 관측 계획 저장·조회·수정·삭제, 같은 밤 시간 겹침 알림 |
| 서버·화면 | FastAPI (대화·SSE 스트리밍·계획·실행 로그 경로 분리), HTML/CSS/JS 플래너(대화)·내 계획·실행 기록 화면, 실시간 실행 단계·Tool 이력·재계획 강조·처리 중 표시·Tool 실패·키 누락 안내 |

### 심화 (F3020 ~ F3023) — 모두 구현

| 기능 | 요약 |
|---|---|
| F3020 이상 징후 판단 | 로깅 Agent 가 규칙으로 반복 호출·재계획 과다·계획 외 호출 등을 판정, 이상일 때만 LLM 원인 진단(판정과 분리), 메인 Agent 가 참조 |
| F3021 Planner·Worker | `AGENT_MODE=planner_worker`. Planner 작업 목록(고정 인자), Worker 는 고칠 수 있는 실패에서만 LLM, 로깅 Agent 검증 → 재구성. 단일 구조와 비교 ([결과](docs/verification/mode_comparison.md)) |
| F3022 RAG 검색 Tool | 한국어 위키백과 관측 문서 45개 → Chroma 색인, 지식 질문에 근거 문서·출처 제시, 색인 없으면 `NO_INDEX` |
| F3023 캘린더 연동 | 일정 조회·등록 Tool(등록은 plan_id 만), 로컬 구현체 ↔ Google Calendar 교체, 그 밤 일정을 제약 판단에 반영 |

### 확장 (X3001 ~ X3006) — 필수·심화를 바꾸지 않고 덧붙인 기능

| 기능 | 요약 |
|---|---|
| 볼거리 계산 Tool | `get_sky_targets` (로컬 계산, PyEphem): 추천 후보의 관측 시간에 높이 뜨는 행성·별자리·성단, 요청한 천체가 그 시간에 보이는지 확인 |
| 답변 스트리밍·후속 질문 | 응답 문장을 실시간으로 표시, 결과에 맞춘 후속 질문 말풍선 |
| 일정 짜기 | 출발지 → 들를 곳 → 관측지 → 들를 곳 → 귀가지, 구간별 실측 이동 시간으로 시간표 계산·지도 표시 |
| 대화 목록 | 대화 다시 열기·삭제, 서버를 다시 켜도 대화 맥락 유지 |
| 볼거리·천문대·밤하늘 페이지 | `guide.html` 10밤 볼거리·천문현상 / `observatories.html` 주변 천문대 지도·오늘 밤 그곳 하늘 / `sky.html` 하늘 시뮬레이터 (달빛·박명·광공해·구름으로 맨눈에 보이는 별 계산). 모두 플래너 계획 요청으로 이어짐 |
| 지도·장소 | 네이버 지도(선택) 경로 표시, 계획 수정 시 장소 검색·지도에서 고르기, 내 위치 |

## 2. 요구사항별 구현과 화면

요구사항마다 구현 방법 · 소스 위치 · 화면을 정리했습니다. 화면은 실제 요청을 보내 찍었고([`capture_req_screens.py`](scripts/capture_req_screens.py)),
**주요 코드 발췌는 [docs/implementation.md](docs/implementation.md)** 에 요구사항별로 있습니다 (소스에서 자동 추출, 줄 번호 링크).

### Tool — F3001 ~ F3004

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3001 Tool 명세·등록 | 모든 Tool 을 `Tool`(이름·'언제 쓰는가' 설명·Pydantic 입력 스키마)로 레지스트리에 등록, Agent 에는 이름·설명·스키마만 전달. `run()` 이 예외를 `ok=false` + 실패 코드로 바꿈. 외부 API 툴 / 로컬 서버 API 툴 구분 | [`tools/base.py`](backend/app/tools/base.py), [`tools/registry.py`](backend/app/tools/registry.py) |
| F3002 후보 조회 | `get_dark_windows`(천문연 출몰시각): 밤마다 달 없는 어두운 시간 창. 날짜 없으면 오늘부터 3밤 기본값 + 기본값 사용 표시. 유성우는 `get_astro_events` 로 극대일 보충 | [`tools/dark_windows.py`](backend/app/tools/dark_windows.py), [`astro_events.py`](backend/app/tools/astro_events.py) |
| F3003 상세정보 조회 | `get_sky_forecast`(기상청 단기예보): 밤 시간별 구름·강수. 예보 범위 밖이면 값을 만들지 않고 `NO_FORECAST`(판단 보류) | [`tools/sky_forecast.py`](backend/app/tools/sky_forecast.py) |
| F3004 보조 정보 | `search_observation_sites`(카카오 로컬: 이름·주소·좌표·링크), `get_drive_time`(카카오모빌리티: 그 시각 출발 이동 시간). 결과 없음 `NO_RESULT`/`NO_ROUTE` | [`tools/sites.py`](backend/app/tools/sites.py), [`drive_time.py`](backend/app/tools/drive_time.py) |

<img src="docs/screenshots/req/f3002_f3007_tools.png" width="330" alt="Tool 호출 이력"> 

<sub>실행 과정의 Tool 호출 묶음을 펼친 화면 — Tool 이름·인자로 얻은 결과·소요 시간·API/캐시 구분 (F3001~F3004, F3007)</sub>

### 메인 Agent — F3005 ~ F3011

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3005 요청 분석 | LLM 이 의도·조건을 JSON 으로 추출 → 규칙이 형식 검사. 기준(밤·출발지)·선호(관측지·목표)·제약(출발·귀가·체류)으로 나누고 말하지 않은 값은 비움. 시작점이 없으면 Tool 전에 되묻기 | [`nodes/analyze.py`](backend/app/agent/nodes/analyze.py), [`conditions.py`](backend/app/agent/conditions.py) |
| F3006 작업 계획 | LLM 이 Tool 설명으로 Tool·순서 선택 → 규칙이 의존성·불필요 Tool 보정(`plan_corrected` 이벤트). 인사·사용법은 계획 건너뜀 | [`nodes/plan.py`](backend/app/agent/nodes/plan.py) |
| F3007 Tool 호출·통합 | 관측지 좌표 → 출몰시각·예보·길찾기로 앞 결과를 다음 입력에 전달, 관측지별 병렬, 실패는 기록하고 계속 | [`nodes/execute.py`](backend/app/agent/nodes/execute.py) |
| F3008 제약 판단 | **달 없는 어두운 시간 ∩ [도착, 철수 시한] ∩ 맑은 시간 − 다른 일정**의 최장 연속 구간 ≥ 최소 관측 시간. 철수 시한은 귀가 시각 − 실측 귀가 이동 시간으로 역산 | [`domain/judge.py`](backend/app/domain/judge.py), [`nodes/judge.py`](backend/app/agent/nodes/judge.py) |
| F3009 재계획 | 충족 0일 때만 원인(달빛·이동 시간·날씨·일정)별 규칙 전략 → 다른 날짜 / 가까운 관측지 / 목표 낮추기, 결과 재사용(`tool_reused`), 상한 3회 | [`nodes/judge.py`](backend/app/agent/nodes/judge.py) |
| F3010 대화 맥락 | 조건·후보 번호·본 관측지·최근 대화만 보관, 바뀐 조건만 덮어씀 | [`memory.py`](backend/app/agent/memory.py), [`conditions.py`](backend/app/agent/conditions.py) |
| F3011 최종 응답 | 계산 결과 JSON 만 LLM 에 전달, 추천·근거(출처)·제외 사유·판단 기준·재계획 이력. 추천 누락 시 LLM 응답 버리고 템플릿 | [`nodes/respond.py`](backend/app/agent/nodes/respond.py) |

<table><tr>
<td width="34%"><img src="docs/screenshots/req/f3005_f3006_analyze_plan.png" alt="분석·계획"><br><sub>F3005·F3006 — LLM 의도·계획과 이유, 규칙 보정</sub></td>
<td width="33%"><img src="docs/screenshots/req/f3009_replan.png" alt="재계획"><br><sub>F3009 — 불충족 → 재계획(원인·전략) → 다시 판단</sub></td>
<td width="33%"><img src="docs/screenshots/req/f3010_context.png" alt="대화 맥락"><br><sub>F3010 — "귀가는 1시로" → 귀가만 바뀌고 출발지·날짜 유지</sub></td>
</tr></table>

<table><tr>
<td width="50%"><img src="docs/screenshots/req/f3011_answer.png" alt="최종 응답"><br><sub>F3011 — 결론·추천·볼거리·재계획·제외·판단 기준, 조건 칩(기준·선호·제약)</sub></td>
<td width="50%"><img src="docs/screenshots/req/f3008_card_basis.png" alt="판단 근거"><br><sub>F3008 — 밤 리본(어둠·달·하늘·관측·철수)과 근거마다 출처(천문연·기상청·카카오)</sub><br><br>
<img src="docs/screenshots/req/f3011_excluded.png" alt="제외 사유"><br><sub>F3011 — 제외 후보와 제외 사유</sub></td>
</tr></table>

### 로깅 — F3012 ~ F3014

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3012 이벤트 발행 | 노드 진입·종료, Tool 요청·응답·소요 시간, LLM 판단과 이유를 이벤트 버스로 발행. 발행자는 구독자를 모름 | [`events/bus.py`](backend/app/events/bus.py), [`nodes/common.py`](backend/app/agent/nodes/common.py) |
| F3013 실행 로그 저장 | 로깅 서브 Agent 가 구독해 LLM 없이 세션 단위로 그대로 저장, 저장 실패해도 대화 계속 | [`logging_agent/agent.py`](backend/app/logging_agent/agent.py), [`storage/runlogs.py`](backend/app/storage/runlogs.py) |
| F3014 조회·삭제 | 세션 목록·실행 순서 상세·삭제(세션별·전체), 수정 API 없음 | [`api/logs.py`](backend/app/api/logs.py), [`frontend/js/logs.js`](frontend/js/logs.js) |

<table><tr>
<td width="60%"><img src="docs/screenshots/03_logs.png" alt="실행 기록"><br><sub>실행 기록 — 요약·실행 흐름(단계별 시간)·단계별 상세</sub></td>
<td width="40%"><img src="docs/screenshots/req/f3013_raw_events.png" alt="원본 이벤트"><br><sub>F3013 — 로깅 Agent 가 저장한 원본 이벤트 그대로</sub></td>
</tr></table>

### 계획 관리 — F3015 ~ F3016

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3015 저장·조회 | 관측지·밤 날짜·관측 시각·출발·귀가·근거·생성 일시 저장, 같은 밤 시간 겹침은 저장하고 응답에 함께 알림 | [`storage/plans.py`](backend/app/storage/plans.py), [`api/plans.py`](backend/app/api/plans.py) |
| F3016 수정·삭제 | 시간·관측지·메모 수정(겹침 재확인), 확인 대화 상자 후 삭제, 목록에 바로 반영 | 〃, [`frontend/js/plans.js`](frontend/js/plans.js) |

<table><tr>
<td width="50%"><img src="docs/screenshots/req/f3015_overlap.png" alt="겹침 알림"><br><sub>F3015 — 같은 밤 시간이 겹치는 계획 알림 (목록 '시간 겹침'·상세 경고)</sub></td>
<td width="50%"><img src="docs/screenshots/req/f3016_edit.png" alt="수정"><br><sub>F3016 — 수정(시간·메모·관측지 검색·지도에서 고르기)</sub><br><br>
<img src="docs/screenshots/req/f3016_delete.png" width="300" alt="삭제"><br><sub>F3016 — 삭제 확인</sub></td>
</tr></table>

### 서버 · 화면 — F3017 ~ F3019

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3017 API 서버 | FastAPI, 대화(`/api/chat`, SSE `/api/chat/stream`)·계획(`/api/plans`)·로그(`/api/logs`) 경로 분리, Pydantic 요청·응답 | [`main.py`](backend/app/main.py), [`api/`](backend/app/api/) · [API 명세서](docs/api_spec.md) |
| F3018 화면 | HTML/CSS/JS 플래너(대화)·내 계획·실행 기록, 모두 백엔드 API 호출 | [`frontend/`](frontend/) |
| F3019 실행 과정·상태 | SSE 이벤트를 실행 순서대로 단계 표시줄·타임라인에, 재계획 지점 주황 강조, 처리 중 표시, Tool 실패·키 누락 안내(키·오류 상세 비노출) | [`js/timeline.js`](frontend/js/timeline.js), [`js/chat.js`](frontend/js/chat.js) |

<table><tr>
<td width="50%"><img src="docs/screenshots/req/f3019_processing.png" alt="처리 중"><br><sub>F3019 — 처리 중: 진행 단계·실시간 Tool 이력</sub></td>
<td width="50%"><img src="docs/screenshots/05_api_key_missing.png" alt="키 누락"><br><sub>F3019·NF3002 — API 키 누락 안내 (키 값 노출 없음)</sub></td>
</tr><tr>
<td><img src="docs/screenshots/06_tool_failure_no_forecast.png" alt="Tool 실패"><br><sub>F3019·NF3003 — Tool 실패(예보 범위 밖)에도 진행, 실패 안내</sub></td>
<td><img src="docs/screenshots/04_api_docs.png" width="320" alt="API 문서"><br><sub>F3017 — FastAPI 문서: 대화·계획·로그 경로 분리</sub></td>
</tr></table>

### 심화 — F3020 ~ F3023

| 요구사항 | 구현 | 소스 |
|---|---|---|
| F3020 이상 징후 판단 | 규칙 판정(반복 호출·재계획 과다·계획 외 호출·응답 없는 호출·응답 불일치), 근거 없으면 '판정 불가', 이상일 때만 LLM 진단(판정과 분리), 메인 Agent 참조 | [`logging_agent/evaluator.py`](backend/app/logging_agent/evaluator.py) |
| F3021 Planner·Worker | 작업 목록·고정 인자, Worker 는 고칠 수 있는 실패에서만 LLM(재시도·건너뜀·계획 변경), 로깅 Agent 검증 → Planner 재구성 | [`nodes/planner.py`](backend/app/agent/nodes/planner.py), [`worker_llm.py`](backend/app/agent/nodes/worker_llm.py) |
| F3022 RAG 검색 | 위키백과 관측 문서 45개 Chroma 색인, 지식 질문에 선택, 근거 문서·출처 표시, 색인 없으면 `NO_INDEX` | [`tools/astro_guide.py`](backend/app/tools/astro_guide.py), [`rag/`](backend/app/rag/) |
| F3023 캘린더 연동 | 등록은 plan_id 만 입력(제목·시각은 저장소에서), 로컬 → Google Calendar 교체, 그 밤 일정을 제약 판단에 반영 | [`tools/schedule.py`](backend/app/tools/schedule.py), [`calendar_sync/`](backend/app/calendar_sync/) |

<table><tr>
<td width="62%"><img src="docs/screenshots/req/f3020_logs_warning.png" alt="이상 판정"><br><sub>F3020 — 재계획 상한 도달 실행: 규칙 판정 '이상'(재계획 과다) + LLM 원인 진단(따로 표시)</sub></td>
<td width="38%"><img src="docs/screenshots/req/f3021_planner_worker.png" alt="Planner Worker"><br><sub>F3021 — 작업 목록(고정 인자) · 오타 관측지에 Worker LLM 재시도 · 로깅 Agent 검증</sub></td>
</tr><tr>
<td><img src="docs/screenshots/req/f3022_rag.png" alt="RAG"><br><sub>F3022 — 지식 질문 → 지식 문서 Tool, 근거 문서 링크</sub></td>
<td><img src="docs/screenshots/req/f3023_calendar.png" alt="캘린더 등록"><br><sub>F3023 — 계획을 Google 캘린더에 등록, 결과 표시</sub></td>
</tr></table>

### 확장 — X3001 ~ X3006

<table><tr>
<td width="50%"><img src="docs/screenshots/req/x3003_trip.png" alt="일정 짜기"><br><sub>X3003 일정 짜기 — 출발지·들를 곳·귀가지, 구간별 이동 시간·지도</sub></td>
<td width="50%"><img src="docs/screenshots/12_sky_page.png" alt="밤하늘"><br><sub>X3005 밤하늘 — 실제로 보이는 별·은하수·구름</sub></td>
</tr><tr>
<td><img src="docs/screenshots/10_guide_page.png" alt="볼거리"><br><sub>X3005 볼거리 — 10밤 볼거리·천문현상</sub></td>
<td><img src="docs/screenshots/11_observatories.png" alt="천문대"><br><sub>X3005 천문대 — 주변 천문대·오늘 밤 그곳 하늘</sub></td>
</tr></table>

## 3. 실행 방법

요구: Python 3.10+ (개발: 3.12), Windows PowerShell 기준

```powershell
# 1) 설치
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 설정 — .env.example 을 복사해 키 입력 (아래 4장)
copy .env.example .env

# 3) 외부 API 연결 확인 (선택)
.\.venv\Scripts\python.exe scripts\check_apis.py

# 4) RAG 색인 만들기 (심화 F3022, 최초 1회 · 약 5분)
.\.venv\Scripts\python.exe scripts\build_rag_index.py --rebuild

# 5) 백엔드 (http://localhost:8000, 문서 /docs)
.\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --port 8000

# 6) 프론트엔드 (다른 터미널, http://localhost:5500)
.\.venv\Scripts\python.exe -m http.server 5500 -d frontend
```

브라우저에서 `http://localhost:5500` 을 엽니다.

| 화면 | 파일 | 구분 |
|---|---|---|
| 플래너 (대화 + 실행 과정) | `chat.html` | 필수 F3018·F3019 |
| 내 계획 (계획 관리·일정) | `plans.html` | 필수 F3015·F3016, 심화 F3023 |
| 실행 기록 (로그·판정) | `logs.html` | 필수 F3014, 심화 F3020 |
| 홈 · 볼거리 · 천문대 · 밤하늘 | `index.html` · `guide.html` · `observatories.html` · `sky.html` | 확장 |

백엔드 주소가 다르면 브라우저 콘솔에서 `localStorage.setItem("apiBase", "http://...")`.
서버 없이 터미널에서 Agent 만 실행: `.\.venv\Scripts\python.exe scripts\chat_cli.py --trace "오늘 밤 별마로천문대에서 별 보고 싶어"`

## 4. API 키 발급 및 설정

| 키 (`.env`) | 발급 | 비고 |
|---|---|---|
| `DATA_GO_KR_KEY` | [공공데이터포털](https://www.data.go.kr) → `한국천문연구원_출몰시각 정보`, `한국천문연구원_천문현상 정보`, `기상청_단기예보 ((구)_동네예보) 조회서비스` 각각 활용신청(자동승인) → 마이페이지 **일반 인증키(Decoding)** | 승인 직후 수십 분간 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` 가 날 수 있음 |
| `KAKAO_REST_API_KEY` | [카카오 디벨로퍼스](https://developers.kakao.com) → 애플리케이션 추가 → **REST API 키** | 로컬 검색·모빌리티 길찾기 공통. 403 이면 콘솔에서 카카오맵 사용 설정 |
| `GMS_KEY` | [SSAFY GMS](https://gms.ssafy.io/web/) | `GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1` |
| (선택) `NAVER_MAP_CLIENT_ID` | [네이버 클라우드 플랫폼](https://console.ncloud.com) → Maps → Application 등록(Dynamic Map 선택) → Web 서비스 URL 에 `http://localhost:5500` → Client ID | 지도 표시. 없으면 실제 경로 모양의 약도로 대신 표시 |
| (선택) Google Calendar | Google Cloud Console → Calendar API 사용 → OAuth 클라이언트(데스크톱) → `data/google_credentials.json` → `scripts/google_auth.py` → `CALENDAR_PROVIDER=google` | 기본은 로컬 저장소 |

키는 `.env` 에만 두고 소스코드에 쓰지 않습니다. 화면과 `/api/health` 에는 설정 여부만 표시됩니다.
상세 절차: [docs/api_sources.md](docs/api_sources.md)

## 5. 외부 API 출처와 이용 조건

| API | 제공 | 용도 | 이용 조건 |
|---|---|---|---|
| 출몰시각 정보 | 한국천문연구원 (공공데이터포털) | 일몰·천문박명·월출·월몰 | 공공데이터포털 이용약관, 개발계정 일 10,000회 |
| 천문현상 정보 | 한국천문연구원 (공공데이터포털) | 유성우 극대 등 | 〃 |
| 단기예보 조회서비스 | 기상청 (공공데이터포털) | 구름(SKY)·강수(PTY/POP) | 공공누리 제1유형(출처표시), 일 10,000회 |
| 로컬 키워드·주소·좌표 검색 | 카카오 | 관측지·출발지 좌표·주소·링크, 내 위치 이름 | 카카오 디벨로퍼스 운영정책, 앱 월 3,000,000회 |
| 미래 운행 정보 길찾기 | 카카오모빌리티 | 출발 시각 기준 이동 시간, 지도 경로 선 | 카카오모빌리티 이용약관, 일 5,000건 무료 |
| Maps (Dynamic Map, 선택) | 네이버 클라우드 플랫폼 | 경로·천문대 지도 | NAVER Cloud Platform 이용약관 (지도 저작권 표시 유지) |
| 한국어 위키백과 | 위키미디어 재단 | RAG 지식 문서, 볼거리 설명 | CC BY-SA 4.0 — 문서 제목·링크 표시 ([목록](docs/rag_sources.md)) |
| 천체 사진 | 위키미디어 공용 (NASA·ESA·ESO 등) | 행성·성단·성운 사진 | 퍼블릭 도메인·CC 만 사용, 저작자·라이선스 표시 ([목록](docs/image_sources.md)) |
| 별 위치·별자리 선·은하수 | d3-celestial (Olaf Frohn) | 별자리 그림, 하늘 지도·시뮬레이터 | BSD-3-Clause |
| SSAFY GMS | SSAFY | LLM·임베딩 | 교육 목적, 기간 내 30,000 크레딧 |

호출 한도·약관 상세: [docs/api_sources.md](docs/api_sources.md). 응답 캐시(30분)와 같은 실행 안 결과 재사용으로 호출 수를 줄입니다.
행성·별 위치 계산은 외부 호출 없이 PyEphem(MIT, 명세 필수 라이브러리 외 추가)으로 합니다.

## 6. 구조

```
backend/app/
  main.py            FastAPI 앱 (라우터 등록, 오류 상세 비노출)
  config.py          환경변수 설정
  agent/             메인 Agent — graph.py (LangGraph 2종), nodes/(analyze·plan·execute·judge·targets·respond·planner·worker_llm·calendar),
                     conditions.py, memory.py, prompts.py, llm.py, suggest.py
  tools/             Tool — base.py(공통 형식), registry.py, 외부 API 툴 5, 로컬 툴(astro_guide, schedule, sky_targets), cache.py, clients.py
  domain/            timeline.py(구간 연산), judge.py(제약 판단 계산식)
  events/bus.py      이벤트 발행·구독
  logging_agent/     로깅 서브 Agent (수집·저장, 이상 징후 판단)
  storage/           SQLite — 계획, 실행 로그, 판정, 대화
  api/               chat · plans · logs · schedule (필수·심화) / sky · maps · trips · conversations (확장)
  rag/, calendar_sync/
frontend/            chat.html(플래너) · plans.html(내 계획) · logs.html(실행 기록) — 필수
                     index.html(홈) · guide.html(볼거리) · observatories.html(천문대) · sky.html(밤하늘) — 확장
                     js/, css/, img/sky/(천체 사진), data/(별·별자리·은하수·설명)
scripts/             API 확인, 검증, 시나리오, 비교, 문서 생성, RAG 색인, 화면 캡처, 천체 자료 받기
docs/                산출물 문서, verification/(검증 결과·증빙), screenshots/
```

## 7. 주요 설정

| 변수 | 기본 | 설명 |
|---|---|---|
| `AGENT_MODE` | `single` | `planner_worker` 로 심화 구조 실행 |
| `MAX_REPLAN` | 3 | 재계획 상한 |
| `MIN_OBSERVE_MIN` | 60 | 최소 연속 관측 시간(분), 대화로 바꿀 수 있음 |
| `DARK_SKY_MIN_KM` | 30 | 광공해 대체 기준 (출발지에서 최소 직선거리) |
| `WORKER_LLM` / `WORKER_MAX_RETRY` | on / 2 | Worker 실패 판단 LLM, 재시도 상한 |
| `LOGGING_AGENT` / `LOGGING_EVAL` | on / on | 로깅 Agent 구독 / 실행 후 판정 |
| `CALENDAR_PROVIDER` | `local` | `google` 로 Google Calendar 연동 |
| `NAVER_MAP_CLIENT_ID` | (없음) | 네이버 지도 표시 (확장, 선택) |
| `SAVE_CONVERSATIONS` | on | 대화 목록 저장 (검증 스크립트는 off) |
