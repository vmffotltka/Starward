# 외부 API 출처 · 이용 조건 · 키 발급 절차

> NF3007(출처와 이용 조건 기록) 및 README "API 키 발급 및 설정 절차" 용 문서.
> 호출 한도·이용 조건은 2026-11-18 각 기관의 활용신청 상세 화면·콘솔에서 직접 확인한 값이다.

## 1. 사용하는 외부 API

| # | API | 제공 기관 | 쓰는 Tool (명세) | 엔드포인트 | 인증 | 호출 한도 | 이용 조건 / 출처 표시 |
|---|---|---|---|---|---|---|---|
| 1 | 출몰시각 정보 (`getLCRiseSetInfo`) | 한국천문연구원 (공공데이터포털) | 후보 조회 F3002 — 관측 가능 시간 창 | `apis.data.go.kr/B090041/openapi/service/RiseSetInfoService` | serviceKey | **개발계정 일 10,000회** (지역별·위치별 조회 각각, 활용신청 화면 확인) | 이용허락범위 제한 없음 · 같은 날짜·좌표(0.1°)는 30분 캐시 |
| 2 | 천문현상 정보 (`getAstroEventInfo`) | 한국천문연구원 (공공데이터포털) | 후보 조회 F3002 보충 — 유성우 등 이벤트 | `apis.data.go.kr/B090041/openapi/service/AstroEventInfoService` | serviceKey | **개발계정 일 10,000회** (2026-11-18 활용신청 화면 확인) | 이용허락범위 제한 없음 (활용신청 화면) · 응답을 24시간 캐시해 호출 절약 |
| 3 | 단기예보 조회서비스 (`getVilageFcst`) | 기상청 (공공데이터포털) | 상세정보 F3003 — 구름(SKY)·강수(PTY/POP) | `apis.data.go.kr/1360000/VilageFcstInfoService_2.0` | serviceKey | **개발계정 일 10,000회** (오퍼레이션별, 활용신청 화면 확인) | **공공누리 제1유형(출처표시), CC BY** → 화면 후보 카드·응답 판단 기준에 '기상청 단기예보' 출처를 항상 표시 · 격자·발표시각 단위 캐시 |
| 4 | 로컬 키워드 검색 (`/v2/local/search/keyword.json`) | 카카오 | 보조 정보 F3004 — 관측지 이름·주소·좌표·링크 | `dapi.kakao.com` | `Authorization: KakaoAK {키}` | **앱 월간 쿼터 3,000,000회** (카카오 디벨로퍼스 > 통계 > 쿼터 > 월간 쿼터 확인) | 카카오 디벨로퍼스 운영정책 · 같은 검색어는 30분 캐시 |
| 5 | 미래 운행 정보 길찾기 (`/v1/future/directions`) | 카카오모빌리티 | 보조 정보 F3004 — 출발 시각 기준 이동 시간·거리 | `apis-navi.kakaomobility.com` | `Authorization: KakaoAK {키}` (4번과 같은 키) | **미래 운행 정보 길찾기 일 5,000건 무료** (카카오모빌리티 개발자 > 가격 및 문의 확인). 초과 시 건당 8원 → 무료 한도 안에서만 사용 (대표 요청 1건 약 10~20건) | 카카오모빌리티 이용약관 · 같은 구간·출발 시(hour)는 30분 캐시, 불충족이 확실한 밤은 호출 생략 |
| 4-1 | 로컬 주소 검색 (`/v2/local/search/address.json`) | 카카오 | 출발지 지역명 → 좌표 (실행 흐름이 직접 사용, Tool 아님) | `dapi.kakao.com` | 4번과 같은 키 | 4번과 공유 | 카카오 디벨로퍼스 운영정책 |
| 6 | 한국어 위키백과 (MediaWiki API) | 위키미디어 재단 | RAG 지식 문서 수집 (F3022, 색인 시 1회) | `ko.wikipedia.org/w/api.php` | 없음 (User-Agent 명시) | 호출 제한(429) 시 Retry-After 대기 | CC BY-SA 4.0 — 인용 시 문서 제목·링크 표시 ([rag_sources.md](rag_sources.md)) |
| - | SSAFY GMS | SSAFY | LLM (의도 분석·계획·응답), 임베딩 (RAG) | `.env` 의 `GMS_BASE_URL` | GMS 키 | **프로젝트 기간(11/18~11/20) 총 30,000 크레딧** — 1회 평균 gpt-4.1-mini 약 6, text-embedding-3-small 약 2, gpt-5.4 약 45 크레딧 (2026-11-18 GMS 사용 현황 화면 확인) | SSAFY 교육 목적 사용 · 요청당 LLM 2~3회 → 대표 요청 1건 약 18 크레딧 |
| - | Google Calendar API (OAuth) | Google | 일정 조회·등록 (F3023, 선택) | `www.googleapis.com/calendar/v3` | OAuth 2.0 (데스크톱 앱, `calendar.events` 범위) | OAuth 앱 '테스트 중' 상태: 테스트 사용자만 허용(한도 100명), 토큰 부여 일 10,000회 (Google 인증 플랫폼 화면 확인). API 호출 할당량: **분당 10,000회, 사용자별 분당 600회** (API 및 서비스 > Google Calendar API > 할당량 확인) | Google API 서비스 약관 · 사용자 본인 캘린더만 접근 |

## 2. 키 발급 절차

### 공공데이터포털 (1~3번 공통 키)
1. https://www.data.go.kr 로그인
2. 아래 3개를 각각 검색해서 **[활용신청]** (개발계정, 자동승인)
   - `한국천문연구원_출몰시각 정보`
   - `한국천문연구원_천문현상 정보`
   - `기상청_단기예보 ((구)_동네예보) 조회서비스`
3. 마이페이지 > 데이터활용 > 인증키 발급현황 에서 **일반 인증키(Decoding)** 를 복사해서 `.env` 의 `DATA_GO_KR_KEY` 에 넣기
   - 키 하나로 승인된 모든 API를 호출할 수 있다.
   - 승인 직후에는 `SERVICE_KEY_IS_NOT_REGISTERED_ERROR` 가 날 수 있다 (반영까지 보통 수십 분~1시간 정도). 이때는 키가 틀린 게 아니므로 기다렸다가 다시 호출한다.
   - Encoding 키를 넣으면 이중 인코딩되어 인증 오류가 난다 → **Decoding 키**를 사용.

### 카카오 (4·5번 공통 키)
1. https://developers.kakao.com 로그인 > 내 애플리케이션 > 애플리케이션 추가하기
2. 앱 키 > **REST API 키** 를 `.env` 의 `KAKAO_REST_API_KEY` 에 넣기
3. 호출 시 403 + `OPEN_MAP_AND_LOCAL` 오류가 나면 콘솔에서 **카카오맵(로컬) 사용 설정**을 켠다.

### SSAFY GMS
1. https://gms.ssafy.io/web/ 에서 키 발급
2. `.env` 의 `GMS_KEY` 에 넣고, GMS 페이지에 안내된 OpenAI 호환 주소가 `GMS_BASE_URL` 과 같은지, 사용할 모델명이 `LLM_MODEL` 에 맞는지 확인

## 3. 호출 확인 (명세 2.7)

```powershell
copy .env.example .env      # 키 채우기
.\.venv\Scripts\python.exe scripts\check_apis.py
```

결과는 `docs/verification/api_check_<시각>.json` 에 저장되며, 기획 검증 결과로 제출물에 포함한다.
