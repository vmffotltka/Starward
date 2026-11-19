# ✦ 별마중 Starward — 천체 관측 플래너

> 별을 마중 나가는 밤을 계획합니다. Agent 기반 도메인 플래너 서비스

> SSAFY AI 코어 프로젝트 3회차

"이번 주 금요일이나 토요일 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전엔 귀가" 같은 요청에 대해
**달 없는 어두운 시간 × 맑은 하늘 × 실제 이동 시간**을 외부 API 값으로 계산해서 관측 계획을 추천하고 저장하는 Agent 서비스입니다.
조건을 만족하는 후보가 없으면 원인(달빛·이동 시간·날씨·일정)에 따라 다른 날짜, 더 가까운 관측지, 목표 낮추기로 **재계획**합니다.

![플래너 화면](docs/screenshots/01_chat_result.png)

**LLM 만으로 답하면 틀리는 이유**: 그날의 월출·월몰·천문박명 시각, 시간별 구름 예보, 출발 시각별 실제 이동 시간을 LLM 은 모릅니다.

## 1. 기능

### 필수 (F3001 ~ F3019)

| 영역 | 기능 |
|---|---|
| Tool | 외부 API 툴 5종 — 관측지 검색(카카오 로컬), 어두운 시간(천문연 출몰시각), 천문현상(천문연), 단기예보(기상청), 이동 시간(카카오모빌리티). 공통 응답 형식·실패 코드, 레지스트리 등록 |
| 메인 Agent | LangGraph `analyze → plan → execute → judge → (replan) → respond`. 조건 추출(기준·선호·제약), Tool 선택(LLM)+규칙 보정, 앞 결과로 다음 인자 채움, 계산식 판정(충족/부분 충족/날씨 미확인/불충족), 원인별 재계획(상한 3), 대화 맥락 |
| 로깅 | 이벤트 버스로 실행 이벤트 발행(단계·Tool·LLM 판단과 이유), 로깅 서브 Agent 가 LLM 없이 세션 단위 저장, 조회·삭제(수정 불가) |
| 볼거리 가이드 | 앞으로 10일 동안 볼 수 있는 행성·성단·별자리 (플래너 왼쪽 탭·홈), 사진·설명(위키백과)·밤별 시각·달 밝기 → "이 밤에 보러 가기"로 바로 계획 요청. 요청한 천체가 관측 시간에 보이는지도 답변에 표시 |
| 볼거리 · 천문대 · 밤하늘 페이지 | `guide.html` 밤별 볼거리 화보·천문현상 / `observatories.html` 주변 천문대 지도·오늘 밤 그곳 하늘·이동 시간 / `sky.html` 하늘 시뮬레이터 전용(주소로 공유). 세 페이지 모두 "계획 짜기"로 플래너에 이어짐 |
| 하늘 시뮬레이터 | 추천 카드·내 계획·볼거리·홈에서 "이 밤 하늘 보기": 그 관측지·그 밤을 지평선에서 올려다본 하늘. 하늘 밝기(광공해 단계, 추정)·달빛·박명·지평선 대기로 맨눈에 실제 보이는 별만 그리고, 기상청 시간별 예보로 구름을 덮는다. 시간 재생·둘러보기·확대 |
| 계획 | 관측 계획 저장·조회·수정·삭제, 같은 밤 시간 겹침 알림, 일정 짜기(출발지 → 들를 곳 → 관측지 → 들를 곳 → 귀가지, 구간별 실제 이동 시간으로 시간표 계산·지도 표시) |
| 서버·화면 | FastAPI (대화·SSE 스트리밍·계획·로그·일정·오늘 밤 하늘), HTML/CSS/JS 홈·플래너(대화)·내 계획·실행 기록 화면, 실시간 실행 단계·타임라인·재계획 강조·오류 안내 |

### 심화 (F3020 ~ F3023) — 모두 구현

| 기능 | 요약 |
|---|---|
| F3020 이상 징후 판단 | 로깅 Agent 가 규칙으로 반복 호출·재계획 과다·계획 외 호출 등을 판정, 이상일 때만 LLM 원인 진단(판정과 분리), 메인 Agent 가 참조 |
| F3021 Planner·Worker | `AGENT_MODE=planner_worker`. Planner 작업 목록(고정 인자), Worker 는 고칠 수 있는 실패에서만 LLM, 로깅 Agent 검증 → 재구성. 단일 구조와 비교 ([결과](docs/verification/mode_comparison.md)) |
| F3022 RAG 검색 Tool | 한국어 위키백과 관측 문서 45개 → Chroma 색인, 지식 질문에 근거 문서·출처 제시, 색인 없으면 `NO_INDEX` |
| F3023 캘린더 연동 | 일정 조회·등록 Tool(등록은 plan_id 만), 로컬 구현체 ↔ Google Calendar 교체, 그 밤 일정을 제약 판단에 반영 |

## 2. 실행 방법

요구: Python 3.10+ (개발: 3.12), Windows PowerShell 기준

```powershell
# 1) 설치
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt

# 2) 설정 — .env.example 을 복사해 키 입력 (아래 3장)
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

브라우저에서 `http://localhost:5500` 을 엽니다 (홈 → 플래너 `chat.html` · 내 계획 `plans.html` · 실행 기록 `logs.html`). 백엔드 주소가 다르면 브라우저 콘솔에서 `localStorage.setItem("apiBase", "http://...")`.
서버 없이 터미널에서 Agent 만 실행: `.\.venv\Scripts\python.exe scripts\chat_cli.py --trace "오늘 밤 별마로천문대에서 별 보고 싶어"`

## 3. API 키 발급 및 설정

| 키 (`.env`) | 발급 | 비고 |
|---|---|---|
| `DATA_GO_KR_KEY` | [공공데이터포털](https://www.data.go.kr) → `한국천문연구원_출몰시각 정보`, `한국천문연구원_천문현상 정보`, `기상청_단기예보 ((구)_동네예보) 조회서비스` 각각 활용신청(자동승인) → 마이페이지 **일반 인증키(Decoding)** | 승인 직후 수십 분간 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` 가 날 수 있음 |
| `KAKAO_REST_API_KEY` | [카카오 디벨로퍼스](https://developers.kakao.com) → 애플리케이션 추가 → **REST API 키** | 로컬 검색·모빌리티 길찾기 공통. 403 이면 콘솔에서 카카오맵 사용 설정 |
| `GMS_KEY` | [SSAFY GMS](https://gms.ssafy.io/web/) | `GMS_BASE_URL=https://gms.ssafy.io/gmsapi/api.openai.com/v1` |
| (선택) `NAVER_MAP_CLIENT_ID` | [네이버 클라우드 플랫폼](https://console.ncloud.com) → Maps → Application 등록(Dynamic Map 선택) → Web 서비스 URL 에 `http://localhost:5500` → Client ID | 계획의 출발지→관측지 경로를 실제 지도에 표시. 없으면 실제 경로 모양의 약도로 대신 표시 |
| (선택) Google Calendar | Google Cloud Console → Calendar API 사용 → OAuth 클라이언트(데스크톱) → `data/google_credentials.json` → `scripts/google_auth.py` → `CALENDAR_PROVIDER=google` | 기본은 로컬 저장소 |

키는 `.env` 에만 두고 소스코드에 쓰지 않습니다. 화면과 `/api/health` 에는 설정 여부만 표시됩니다.
상세 절차: [docs/api_sources.md](docs/api_sources.md)

## 4. 외부 API 출처와 이용 조건

| API | 제공 | 용도 | 이용 조건 |
|---|---|---|---|
| 출몰시각 정보 | 한국천문연구원 (공공데이터포털) | 일몰·천문박명·월출·월몰 | 공공데이터포털 이용약관, 일일 트래픽 한도 내 호출 |
| 천문현상 정보 | 한국천문연구원 (공공데이터포털) | 유성우 극대 등 | 〃 |
| 단기예보 조회서비스 | 기상청 (공공데이터포털) | 구름(SKY)·강수(PTY/POP) | 〃 |
| 로컬 키워드·주소 검색 | 카카오 | 관측지·출발지 좌표·주소·링크 | 카카오 디벨로퍼스 운영정책 |
| 미래 운행 정보 길찾기 | 카카오모빌리티 | 출발 시각 기준 이동 시간, 지도에 그릴 경로 선 | 카카오모빌리티 이용약관 |
| Maps (Dynamic Map, 선택) | 네이버 클라우드 플랫폼 | 계획 화면의 경로 지도 | NAVER Cloud Maps 이용약관 (지도 저작권 표시 유지) |
| 한국어 위키백과 | 위키미디어 재단 | RAG 지식 문서 | CC BY-SA 4.0 — 응답에 문서 제목·링크 표시 ([목록](docs/rag_sources.md)) |
| 천체 사진 | 위키미디어 공용 (NASA·ESA·ESO 등) | 행성·성단·성운 사진 | 퍼블릭 도메인·CC 만 사용, 저작자·라이선스 표시 ([목록](docs/image_sources.md), 홈 화면 '저작자·라이선스 목록') |
| 별자리 선·별 위치 | d3-celestial (Olaf Frohn) | 별자리 그림, 오늘 밤 하늘 지도 | BSD-3-Clause |

호출 한도·약관 상세: [docs/api_sources.md](docs/api_sources.md). 응답 캐시(30분)와 같은 실행 안 결과 재사용으로 호출 수를 줄입니다.

## 5. 구조

```
backend/app/
  main.py            FastAPI 앱 (대화·계획·로그·일정 라우터, 오류 상세 비노출)
  config.py          환경변수 설정
  agent/             메인 Agent — graph.py (LangGraph 2종), nodes/(analyze·plan·execute·judge·respond·planner·worker_llm·calendar),
                     conditions.py, memory.py, prompts.py, llm.py
  tools/             Tool — base.py(공통 형식), registry.py, 외부 API 툴 5, 로컬 툴(astro_guide, schedule, sky_targets), cache.py, clients.py
  domain/            timeline.py(구간 연산), judge.py(제약 판단 계산식)
  events/bus.py      이벤트 발행·구독
  logging_agent/     로깅 서브 Agent (수집·저장, 이상 징후 판단)
  storage/           SQLite — 계획, 실행 로그, 판정
  rag/, calendar_sync/
frontend/            index.html(홈) · chat.html(플래너) · guide.html(볼거리) · observatories.html(천문대) · sky.html(밤하늘) ·
                     plans.html(내 계획·일정) · logs.html(실행 기록),
                     js/, css/, img/sky/(천체 사진), data/(별자리 선·별·사진 출처)
scripts/             API 확인, 검증, 시나리오, 비교, 문서 생성, RAG 색인, 화면 캡처(capture_screens.py), 천체 자료 받기(fetch_sky_assets.py)
docs/                산출물 문서, verification/(검증 결과·증빙), screenshots/
```

## 6. 산출물

| 산출물 | 문서 |
|---|---|
| 기획 | [docs/planning.md](docs/planning.md) |
| 요구사항 정의서 | [docs/requirements.md](docs/requirements.md) (도메인 근거, 요구사항 표, 기획 검증과 설계 변경) |
| Agent 설계 문서 | [docs/agent_design.md](docs/agent_design.md) |
| Tool 정의서 | [docs/tool_spec.md](docs/tool_spec.md) |
| API 명세서 | [docs/api_spec.md](docs/api_spec.md) (+ 실행 중 `http://localhost:8000/docs`) |
| 검증 결과 | [docs/verification/README.md](docs/verification/README.md), 실행 로그 샘플 [sample_run_log.md](docs/verification/sample_run_log.md), 구조 비교 [mode_comparison.md](docs/verification/mode_comparison.md), 스크린샷 [docs/screenshots/](docs/screenshots/) |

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
