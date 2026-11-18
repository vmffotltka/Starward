# 구조 변경 전후 비교 (F3021)

- 실행: 2026-11-18 14:15 KST, 모델 gpt-4.1-mini, 실행마다 외부 API 캐시 초기화
- 같은 요청 6개를 세 구조로 실행. LLM 호출 수는 요청 1건 기준 (로깅 Agent 의 사후 진단 제외)

## 요청별 결과

| 요청 | 구조 | 결과 | 재계획 | LLM 호출 (노드별) | Tool 호출 | 응답 시간 |
|---|---|---|---|---|---|---|
| R1 한 번에 충족 | 단일 Agent | answered | 0 | 3 (analyze 1, plan 1, respond 1) | 4 | 9.9s |
| R1 한 번에 충족 | Planner·Worker (Worker LLM 켬) | answered | 0 | 2 (analyze 1, respond 1) | 4 | 6.0s |
| R1 한 번에 충족 | Planner·Worker (Worker LLM 끔) | answered | 0 | 2 (analyze 1, respond 1) | 4 | 6.7s |
| R2 재계획 | 단일 Agent | answered | 1 | 3 (analyze 1, plan 1, respond 1) | 27 | 14.8s |
| R2 재계획 | Planner·Worker (Worker LLM 켬) | answered | 1 | 2 (analyze 1, respond 1) | 27 | 13.8s |
| R2 재계획 | Planner·Worker (Worker LLM 끔) | answered | 1 | 2 (analyze 1, respond 1) | 27 | 14.6s |
| R3 상한 도달 | 단일 Agent | limit_reached | 3 | 3 (analyze 1, plan 1, respond 1) | 77 | 25.8s |
| R3 상한 도달 | Planner·Worker (Worker LLM 켬) | limit_reached | 3 | 2 (analyze 1, respond 1) | 77 | 24.1s |
| R3 상한 도달 | Planner·Worker (Worker LLM 끔) | limit_reached | 3 | 2 (analyze 1, respond 1) | 77 | 24.8s |
| R4 예보 범위 밖 | 단일 Agent | partial | 0 | 3 (analyze 1, plan 1, respond 1) | 9 | 11.0s |
| R4 예보 범위 밖 | Planner·Worker (Worker LLM 켬) | partial | 0 | 2 (analyze 1, respond 1) | 8 | 9.0s |
| R4 예보 범위 밖 | Planner·Worker (Worker LLM 끔) | partial | 0 | 2 (analyze 1, respond 1) | 8 | 9.4s |
| R8 사실 조회 | 단일 Agent | answered | 0 | 3 (analyze 1, plan 1, respond 1) | 1 | 4.7s |
| R8 사실 조회 | Planner·Worker (Worker LLM 켬) | answered | 0 | 3 (analyze 1, planner 1, respond 1) | 1 | 4.5s |
| R8 사실 조회 | Planner·Worker (Worker LLM 끔) | answered | 0 | 3 (analyze 1, planner 1, respond 1) | 1 | 4.6s |
| T1 관측지 오타 | 단일 Agent | exhausted | 0 | 3 (analyze 1, plan 1, respond 1) | 2 | 5.2s |
| T1 관측지 오타 | Planner·Worker (Worker LLM 켬) | answered | 0 | 3 (analyze 1, worker 1, respond 1) | 5 | 7.5s |
| T1 관측지 오타 | Planner·Worker (Worker LLM 끔) | asked | 0 | 1 (analyze 1) | 2 | 2.1s |

## 구조별 평균

| 구조 | 평균 재계획 | 평균 LLM 호출 | 평균 응답 시간 | 추천·답변 성공 |
|---|---|---|---|---|
| 단일 Agent | 0.67 | 3.00 | 11.9s | 4/6 |
| Planner·Worker (Worker LLM 켬) | 0.67 | 2.33 | 10.8s | 5/6 |
| Planner·Worker (Worker LLM 끔) | 0.67 | 2.00 | 10.3s | 4/6 |

## 분석

1. **LLM 호출 수**: 단일 Agent 는 요청마다 분석·계획·응답 3회. Planner·Worker 는 관측 계획의 작업 목록을 규칙으로 만들어
   계획 LLM 이 빠지므로 2회. 사실 조회(R8)는 필요한 Tool 이 질문마다 달라 Planner 가 LLM 을 써서 3회로 같다.
2. **재계획 횟수**: 세 구조 모두 같다. 재계획 전략은 어느 구조든 judge 의 규칙(원인 → 전략)으로 고르기 때문이다.
   → 구조를 나눠도 재계획 판단이 흔들리지 않는다 (상한 3회 도달 R3 도 동일).
3. **응답 시간**: Planner·Worker 가 평균 1~1.5초 빠르다. 줄어든 계획 LLM 호출(약 1~1.5초) 만큼이다.
   응답 시간의 대부분은 외부 API 호출(R3 은 Tool 77회)이 차지한다.
4. **Worker LLM 판단의 효과 (T1 관측지 오타)**:
   - 단일 Agent: 관측지 검색 결과 없음 → 사용자가 지목한 관측지라 재계획 전략이 없음 → `exhausted` (해결 못 함)
   - Planner·Worker + Worker LLM: 결과 없음(NO_RESULT) → Worker 가 LLM 으로 검색어만 고쳐(`별마로천문데`→`별마로천문대`) 같은 Tool 재시도 → `answered`
   - Planner·Worker, Worker LLM 끔: Worker 가 규칙으로 계획 변경 요청 → Planner 가 되묻기 → `asked` (LLM 1회로 가장 빠르지만 사용자가 다시 입력해야 함)
   → Worker LLM 은 정상 경로에서는 0회 호출이고, 인자를 고칠 여지가 있는 실패에서만 1회 써서 해결률을 올린다.

## 실행 흐름

**R1 한 번에 충족**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → respond`

**R2 재계획**
- 단일 Agent: `analyze → plan → execute → judge → replan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`

**R3 상한 도달**
- 단일 Agent: `analyze → plan → execute → judge → replan → execute → judge → replan → execute → judge → replan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`

**R4 예보 범위 밖**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → respond`

**R8 사실 조회**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → respond`

**T1 관측지 오타**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → planner → respond`

