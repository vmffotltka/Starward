# 검증 결과 (명세 4장)

- 최종 실행일: 2026-11-19 12:02~12:07 (2일차, 확장 기능 추가 후 전체 재실행), 모델 `gpt-4.1-mini` (SSAFY GMS), 외부 API 실제 호출
- 1일차(11-18) 결과 파일도 이 폴더에 남겨 두었다 (`*_20261118_*.json`). 모든 확인은 스크립트로 다시 실행할 수 있다. 화면 캡처는 [`../screenshots/`](../screenshots/).
- 확장 기능(X3001~X3006, [요구사항 정의서 2.1](../requirements.md))을 더한 뒤에도 필수·심화 검증은 모두 같은 기준으로 통과했다.
  달라진 점은 요청당 LLM 호출이 1회 늘어난 것(후속 질문 X3002, 응답과 병렬)과 관측 계획 끝에 `targets` 단계가 생긴 것이다.

| 영역 | 스크립트 | 결과 | 증빙 |
|---|---|---|---|
| 기획 검증 (2.7) | `scripts/check_apis.py` | 외부 API 5종 + GMS 호출 성공 | [plan_check.md](plan_check.md), `api_check_*.json` |
| 4.1 Tool | `scripts/verify_tools.py` | **26/26** (볼거리 Tool 3건 포함) | `tools_check_20261119_1202.json` |
| 4.2 메인 Agent | `scripts/run_scenarios.py`, `backend/tests/*` | 시나리오 **10/10**, 단위 테스트 **11/11** | `scenarios_20261119_1204.json`, [agent_graph.md](agent_graph.md), [sample_run_log.md](sample_run_log.md) |
| 4.3~4.5 로깅·계획·서버 | `scripts/verify_api.py` (서버 실행 중) | **26/26** | `api_server_check_20261119_1207.json` |
| 4.6 F3020 | `scripts/verify_logging_eval.py` | **9/9** | `logging_eval_check_20261119_1203.json` |
| 4.6 F3021 | `scripts/verify_planner_worker.py`, `scripts/compare_modes.py` | **17/17** + 구조 비교 | `planner_worker_check_20261119_1204.json`, [mode_comparison.md](mode_comparison.md) |
| 4.6 F3022 | `scripts/verify_rag.py` | **8/8** | `rag_check_20261119_1202.json` |
| 4.6 F3023 | `scripts/verify_calendar.py`, `scripts/verify_calendar_google.py` | **12/12** + 실계정 **7/7** (11-18) | `calendar_check_20261119_1202.json`, `calendar_google_check_20261118_1512.json` |
| 4.9 심화 vs 필수 비교 | `scripts/compare_deep.py`, `scripts/compare_modes.py` | F3020~F3023 모두 비교 | [deep_vs_base.md](deep_vs_base.md), [mode_comparison.md](mode_comparison.md) |

## 4.1 Tool 확인 (F3001 ~ F3004)

| 확인 항목 | 결과 |
|---|---|
| 등록 Tool 이름·설명·입력 스키마 출력 | 외부 5 + 로컬 3, `GET /api/tools`, [../tool_spec.md](../tool_spec.md) |
| 정상 호출 / 실패 호출이 예외 없이 실패 형식으로 | `NO_RESULT`·`NO_ROUTE`·`NO_FORECAST`·`INVALID_INPUT`·`MISSING_ARG`·`NO_API_KEY`(4개 Tool) 모두 `ok=false` + 코드 |
| 기준 날짜 기본값 | 날짜 생략 → 오늘부터 3밤, `meta.defaulted` + 안내 문구 |
| 요청 기준 ≠ 실제 조회 기준 표시 | 예보 끝자락 밤 → `partial/estimated` + "18:00~01:00 만 예보", 지난 출발 시각 → "지금 출발 기준" |
| 후보 Tool 식별자·좌표 → 다음 Tool | 관측지 검색 좌표 → 출몰시각·예보·길찾기 (같은 실행 안 연결) |
| 판단 속성이 비면 임의로 채우지 않음 | 월몰 빈 값 → 사건 없음 처리, 예보 없음 → '날씨 미확인'(충족으로 단정 안 함, test_judge) |
| 보조 정보 결과 없음 형식 | `NO_RESULT` ('...' 검색 결과가 없습니다 (조건)) |

## 4.2 메인 Agent 실행 흐름 (F3005 ~ F3011)

| 확인 항목 | 결과 |
|---|---|
| 추출 조건 출력, 없는 조건을 채우지 않음 | 응답 `conditions` (기준·선호·제약), 이벤트 `llm_decision.changes` — R6 "새벽 2시 전엔 돌아와야 해" 는 출발지·날짜 없이 되묻기 |
| 그래프 분석 → 계획 → 실행 → 판단 → 응답 | [agent_graph.md](agent_graph.md) (mermaid) |
| Tool 필요/불필요 요청의 계획이 다름 | R5 인사 → Tool 0회, R8 사실 조회 → 출몰시각 1개, R1 계획 → 4개 |
| 앞 Tool 결과 → 다음 입력, 일부 실패에도 진행 | R4: 예보 3회 `NO_FORECAST` 실패에도 어두운 시간·관측지로 조건부 추천 |
| 계산 값과 판정이 응답 기준과 일치 | 후보 카드·응답의 관측 구간 = judge 계산값 (응답은 계산 JSON 으로만 생성, 불일치 시 템플릿) |
| 확인 못 하는 값을 만들지 않음 | 광공해 → '직선 30km 이상' 대체 기준 명시, 예보 없음 → 추정 표시 |
| 재계획 시 이미 확보한 결과를 다시 호출하지 않음 | R2 재계획 라운드: `tool_reused` 12건(호출 생략) + 출몰시각 캐시 재사용 |
| 상한 도달 시 멈추고 사유 응답 | R3 재계획 3회 `limit_reached`, R3b `MAX_REPLAN=1` |
| 후속 요청에서 바뀐 조건만 갱신 | R7 "귀가는 새벽 1시까지로 바꿔줘" → 출발지·목표 유지, 귀가만 01:00 |
| 응답에 추천·보조 정보·판단 기준·근거·제외 사유 | [sample_run_log.md](sample_run_log.md) 최종 응답, 스크린샷 01 |

## 4.3 로깅 Agent 와 실행 로그 (F3012 ~ F3014)

단계 진입·종료 / Tool 요청·응답·소요 시간 / LLM 판단과 이유 발행, 발행 24건 = 저장 24건, 실행 순서 보존, 세션 분리, 목록·상세·삭제,
**수정 API 없음 (PUT/PATCH 405)**, 로깅 Agent 코드에 LLM 호출 없음, **구독자 없음·고장 난 구독자에도 메인 Agent 정상 응답**.

## 4.4 계획 관리 (F3015 ~ F3016)

저장(핵심 값 + 생성 일시), **같은 밤 시간 겹침 → 저장 후 겹치는 계획 반환**, 목록·상세, 수정(겹침 재확인), 잘못된 값 422, 삭제.
화면: 스크린샷 02 (겹침 배지, 수정·삭제·캘린더 등록).

## 4.5 서비스 구성과 화면 (F3017 ~ F3019)

화면 캡처는 `scripts/capture_screens.py` 로 다시 만들 수 있다 (헤드리스 Edge, 실제 백엔드에 요청을 보내 결과를 찍음).

| 스크린샷 | 내용 |
|---|---|
| [00_home.png](../screenshots/00_home.png) | 홈 (밤하늘 배경: 색이 다른 별·별자리 연결·유성·오늘 위상의 달, 오늘 밤 하늘 실시간 카드 — 출몰시각·단기예보·볼거리, 내 위치로 보기) |
| [01_chat_result.png](../screenshots/01_chat_result.png) | 플래너: 대화 + 실행 단계 표시줄(분석·계획·실행·판단·응답, 재계획 횟수) + 타임라인(Tool·LLM 판단 이유·재계획 강조), 추천 카드(일정: 출발→도착→관측→철수→귀가 + 경로 지도 / 하늘·근거 / 볼거리 탭), 답변 스트리밍, 후속 질문 말풍선 |
| [02_plans.png](../screenshots/02_plans.png) | 내 계획 (밤별 묶음, 시간 겹침, 일정표·경로 지도, 밤 리본, 이 밤의 볼거리, 캘린더 등록 결과, 수정 대화 상자(장소 검색·지도), 내 일정 탭) |
| [03_logs.png](../screenshots/03_logs.png) | 실행 기록 상세 (요약 타일, 실행 흐름 — 단계별 시간 막대, 로깅 Agent 판정, 단계별로 묶은 Tool 호출, 원본 이벤트) |
| [07_tonight_sky.png](../screenshots/07_tonight_sky.png) | 홈 '오늘 밤 하늘': 하늘 지도(별·별자리 선·행성·달, 시간 막대로 밤새 하늘 변화) + 볼거리 사진 카드 ([사진 출처](../image_sources.md)) |
| [08_sky_guide.png](../screenshots/08_sky_guide.png) | 볼거리 가이드: 플래너 왼쪽 목록 → 상세(사진·위키백과 설명·밤별 시각·달 밝기) → "이 밤 계획"으로 날짜 칩을 채워 계획 요청 |
| [09_sky_simulator.png](../screenshots/09_sky_simulator.png) | 하늘 시뮬레이터: 그 장소·그 밤 지평선 시점(별 6등급 5,044개·별자리·은하수·행성·달), 하늘 밝기·달빛·박명·대기 감쇠로 맨눈 한계 등급 계산, 시간별 구름 예보 반영, 시간 재생 |
| [10_guide_page.png](../screenshots/10_guide_page.png) | 볼거리 페이지: 밤 고르기(달 밝기)·그 밤 요약·천문현상(한국천문연구원)·사진 카드 → 하늘에서 보기 / 보러 가기 |
| [11_observatories.png](../screenshots/11_observatories.png) | 천문대 페이지: 기준 위치 주변 천문대 지도·목록(거리 필터) → 오늘 밤 그곳 하늘·볼거리·이동 시간 → 하늘 보기 / 계획 짜기 |
| [12_sky_page.png](../screenshots/12_sky_page.png) | 밤하늘 페이지: 장소·밤·찾아볼 천체를 고르는 하늘 시뮬레이터 (주소로 공유 가능) |
| [04_api_docs.png](../screenshots/04_api_docs.png) | FastAPI 문서 (대화·계획·로그·일정 경로 분리) |
| [05_api_key_missing.png](../screenshots/05_api_key_missing.png) | API 키 누락 안내 (배너 + 답변, 키 값은 노출 안 함) |
| [06_tool_failure_no_forecast.png](../screenshots/06_tool_failure_no_forecast.png) | Tool 실패 안내 (예보 범위 밖 ×3, 나머지 단계 진행) |

## 4.6 심화 기능

- **F3020**: 반복 호출·계획 외 호출(로그 주입)·재계획 과다(실제 R3) → 각각 '이상' + 진단 / 근거 없음 → '판정 불가' / 정상 실행 LLM 0회 / 진단 실패해도 판정 유지 / 메인 Agent 가 직전 판정 참조.
- **F3021**: 작업 목록·수행 결과 형식, 고정 인자 표시, 정상 경로 Worker LLM 0회, 치명적 실패·필수 인자 누락·고칠 인자 없는 실패에 LLM 없음, 고정 인자 변경 제안 거부, 오타 관측지 → Worker LLM 이 검색어만 고쳐 재시도 성공, Worker LLM 끔 → Planner 되묻기, 로깅 Agent 이상 판정 → Planner 재구성 → 재검증 정상. 비교: [mode_comparison.md](mode_comparison.md).
- **F3022**: 지식 질문 3개에서 RAG Tool 선택 + 근거 문서 링크, 관측 계획엔 미사용, 색인 없음 → `NO_INDEX` + "아직 모으지 못했다".
- **F3023**: 로컬 구현체 조회·등록, 등록 입력은 plan_id 하나, 등록 일정 제목·시각 = 저장소 값, 중복 방지, Google 구현체로 교체해도 출력 형식 동일(가짜 서비스), 미연결 `NO_CALENDAR_AUTH`, **일정('야간 회의' 01:00~03:30)이 제약 판단에 반영**.

## 4.7 대표 시나리오 검증

| # | 요청 | 경우 | 기대 동작 | 실제 결과 (재계획 / LLM / Tool / 시간) |
|---|---|---|---|---|
| R1 | 오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어 | 한 번에 충족 | 달 진 뒤 ~04:00 충족 | answered (0 / 4 / 5 / 10.4s) — 기대와 같음, 볼거리 함께 제시 |
| R2 | 오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해 | 재계획 | 달 때문에 불충족 → 목표 낮추기 | answered (1 / 4 / 36 / 20.5s) — 달빛 무관 관측으로 3곳 추천 |
| R3 | 아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해 | 상한 도달 | 3회 후 중단, 조건 조정 안내 | limit_reached (3 / 4 / 77 / 23.9s) — 다른 날짜 → 목표 낮추기 → 가까운 관측지 |
| R3b | (R3, `MAX_REPLAN=1`) | 상한 설정 | 1회 후 중단 | limit_reached (1 / 4 / 33 / 10.5s) |
| R3c | 금요일 밤 서울 출발, 은하수, 저녁 7시 반 전 귀가 | 바꿀 조건 없음 | 재계획 없이 이유 안내 | exhausted (0 / 4 / 8 / 6.6s) — 완전히 어두운 시간이 귀가 전에 부족 |
| R4 | 12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야 | Tool 실패 | 예보 실패에도 진행, 날씨 미확인 | partial (0 / 4 / 12 / 9.3s) — `NO_FORECAST`, 극대일 밤 조건부 추천 |
| R5 | 안녕! 이거 어떻게 쓰는 거야? | Tool 불필요 | 계획 건너뜀 | chat (0 / 3 / 0 / 2.3s) |
| R6 | 새벽 2시 전엔 돌아와야 해 | 되묻기 | Tool 호출 전 되묻기 | asked (0 / 1 / 0 / 1.4s) |
| R7 | 내일 밤 서울 출발 별 보러 갈래 → 귀가는 새벽 1시까지로 바꿔줘 | 맥락 유지 | 귀가만 갱신 | answered (1 / 4 / 23 / 8.9s) — 출발지 유지, return_by 01:00 |
| R8 | 오늘 서울 월몰 몇 시야? | 사실 조회 | 출몰시각만 | answered (0 / 4 / 1 / 3.9s) |

LLM 호출 4회 = 의도 분석 1 + 계획 1 + 응답 문장 1 + 후속 질문 1(확장 X3002, 응답과 병렬). 1일차 결과(LLM 3회)는 `scenarios_20261118_1606.json`.

### 기대와 실제가 달랐던 경우와 수정

| 발견 | 원인 | 수정 |
|---|---|---|
| R2 후속 "같은 날 다른 관측지로" 응답에 "추천 후보 없음" (계산상 3곳 충족) | 같은 관측지가 '원래 목표로 불충족' 제외 목록에도 있어 LLM 혼동 | 응답 데이터 정리(원래 목표 결과 분리) + 추천 이름 누락 시 LLM 응답 거부·템플릿 대체 |
| R3 이 상한 대신 2회 만에 종료, 사유 "어두운 시간 0분" | 사유 문구가 달 없는 시간 길이를 출력, '어둠 부족'에 무의미한 '가까운 관측지' 전략 | 사유를 어두운 시간 길이로 수정, `dark` 원인 전략에서 관측지 변경 제외, 원인 분류(`moon`/`time`/`dark`) 세분화 |
| "이번 주 아무 날이나" → 되묻기 | LLM 이 '날짜를 정하지 않음'을 '해석 불가'로 판단 | 프롬프트에 '날짜 미지정 = 기본 날짜' 규칙 명시 |
| R8 "서울 월몰" → 30km 떨어진 천문대 기준 응답 / 이후 되묻기 | 사실 조회에 관측지 검색 사용, 장소를 조건으로 못 뽑음 | 사실 조회는 지역 좌표 사용(규칙), 기준 장소는 region 으로 받도록 프롬프트 보완 |
| 출발지 '서울' → '청계천' | 키워드 검색 첫 결과 사용 | 지역명은 주소 검색 우선 |
| 재계획 라운드에서 같은 인자 Tool 재호출 | 캐시는 외부 API 만 막음 | 같은 실행 안 결과 재사용(`tool_reused`) |

## 4.8 비기능 요구사항

| 번호 | 확인 | 결과 |
|---|---|---|
| NF3001 | 추적 파일·검증 JSON 에 키 문자열 검색 | 0건 (`.env` 는 `.gitignore`, 커밋마다 `git grep --cached` 검사) |
| NF3002 | 화면에 키·오류 상세 노출 | `/api/health` 는 bool 만, 오류는 사용자 메시지만 (스크린샷 05, 422 응답에 Traceback 없음) |
| NF3003 | Tool 실패 시 서비스 유지 | R4(예보 실패), 키 없는 서버(스크린샷 05), Tool 키 제거 테스트 모두 응답 반환 |
| NF3004 | 재계획 상한 | R3·R3b 상한에서 정지, Worker 재시도 상한 2 |
| NF3005 | 응답 시간 | 대표 요청 1.4 ~ 20.5초, 최악(재계획 3회) 약 24초 (Google 캘린더 조회·출발/귀가 이동 시간 실측 포함). 진행 단계를 SSE 로 실시간 표시하고, 응답 문장은 생성되는 대로 스트리밍 |
| NF3006 | 모듈 분리 | `frontend/` ↔ `backend/`, `agent/nodes/*`, `tools/*`, `events/`, `logging_agent/`, `storage/`, `api/*` |
| NF3007 | 출처·이용 조건 | [../api_sources.md](../api_sources.md) (외부 API 11종·오픈 데이터, 호출 한도·약관), [../rag_sources.md](../rag_sources.md), [../image_sources.md](../image_sources.md) (사진 저작자·라이선스, 설명 출처) |

## 4.9 제출 전 점검

- [x] 필수 기능 F3001 ~ F3019 동작
- [x] 심화 F3020 ~ F3023 동작, 필수 구조와 비교 ([deep_vs_base.md](deep_vs_base.md), [mode_comparison.md](mode_comparison.md))
- [x] 스크린샷·실행 로그 첨부 (`../screenshots/`, [sample_run_log.md](sample_run_log.md))
- [x] 요구사항 정의서·Agent 설계 문서·Tool 정의서·API 명세서·소스코드·실행 로그 샘플·README
- [ ] 3일차 셀프 체크리스트 (배포 후 진행)
- [x] `api_sources.md` 의 호출 한도·라이선스 (각 콘솔에서 확인 후 기입, 기상청은 출처표시 의무 → 화면에 표시)
- [x] 확장 기능 추가 후 전체 재검증 (11-19), 비교·실행 로그 샘플·API 문서 화면 재생성, 확장 출처(NF3007) 기록

## 다시 실행하기

```powershell
.\.venv\Scripts\python.exe scripts\verify_tools.py
.\.venv\Scripts\python.exe scripts\run_scenarios.py
.\.venv\Scripts\python.exe backend\tests\test_judge.py; .\.venv\Scripts\python.exe backend\tests\test_timeline.py
# 서버 실행 후
.\.venv\Scripts\python.exe scripts\verify_api.py
.\.venv\Scripts\python.exe scripts\verify_logging_eval.py
.\.venv\Scripts\python.exe scripts\verify_planner_worker.py
.\.venv\Scripts\python.exe scripts\compare_modes.py
.\.venv\Scripts\python.exe scripts\verify_rag.py
.\.venv\Scripts\python.exe scripts\verify_calendar.py
.\.venv\Scripts\python.exe scripts\compare_deep.py; .\.venv\Scripts\python.exe scripts\gen_sample_log.py
.\.venv\Scripts\python.exe scripts\capture_screens.py      # 스크린샷 (정적 서버 5500 도 실행 중이어야 함)
```

## 추가: F3023 Google Calendar 실계정 확인 (2026-11-18 15:12)

`scripts/verify_calendar_google.py` — **7/7** (`calendar_google_check_20261118_1512.json`): Google 구현체 조회, 실제 Google 일정('야간 회의 (플래너 테스트)' 01:00~03:30)이 관측 계획 판단에 반영 → 사유 '그 밤 다른 일정 … 때문에 관측 가능한 시간이 30분', `register_calendar(plan_id=6)` 로 Google 일정 등록(제목·시각 = 저장소 값), 테스트 일정 삭제.

