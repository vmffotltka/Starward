# 구조 변경 전후 비교 (F3021)

- 실행: 2026-11-19 12:03 KST, 모델 gpt-4.1-mini, 실행마다 외부 API 캐시 초기화
- 같은 요청 6개를 세 구조로 실행. LLM 호출 수는 요청 1건 기준 (로깅 Agent 의 사후 진단 제외)

## 요청별 결과

| 요청 | 구조 | 결과 | 재계획 | LLM 호출 (노드별) | Tool 호출 | 응답 시간 |
|---|---|---|---|---|---|---|
| R1 한 번에 충족 | 단일 Agent | answered | 0 | 4 (analyze 1, plan 1, respond 2) | 5 | 10.9s |
| R1 한 번에 충족 | Planner·Worker (Worker LLM 켬) | answered | 0 | 3 (analyze 1, respond 2) | 5 | 7.4s |
| R1 한 번에 충족 | Planner·Worker (Worker LLM 끔) | answered | 0 | 3 (analyze 1, respond 2) | 5 | 7.7s |
| R2 재계획 | 단일 Agent | answered | 1 | 4 (analyze 1, plan 1, respond 2) | 36 | 22.0s |
| R2 재계획 | Planner·Worker (Worker LLM 켬) | answered | 1 | 3 (analyze 1, respond 2) | 36 | 20.1s |
| R2 재계획 | Planner·Worker (Worker LLM 끔) | answered | 1 | 3 (analyze 1, respond 2) | 36 | 20.6s |
| R3 상한 도달 | 단일 Agent | limit_reached | 3 | 4 (analyze 1, plan 1, respond 2) | 77 | 29.8s |
| R3 상한 도달 | Planner·Worker (Worker LLM 켬) | limit_reached | 3 | 3 (analyze 1, respond 2) | 77 | 27.4s |
| R3 상한 도달 | Planner·Worker (Worker LLM 끔) | limit_reached | 3 | 3 (analyze 1, respond 2) | 77 | 27.2s |
| R4 예보 범위 밖 | 단일 Agent | partial | 0 | 4 (analyze 1, plan 1, respond 2) | 12 | 12.9s |
| R4 예보 범위 밖 | Planner·Worker (Worker LLM 켬) | partial | 0 | 3 (analyze 1, respond 2) | 11 | 11.2s |
| R4 예보 범위 밖 | Planner·Worker (Worker LLM 끔) | partial | 0 | 3 (analyze 1, respond 2) | 11 | 11.2s |
| R8 사실 조회 | 단일 Agent | answered | 0 | 4 (analyze 1, plan 1, respond 2) | 1 | 4.7s |
| R8 사실 조회 | Planner·Worker (Worker LLM 켬) | answered | 0 | 4 (analyze 1, planner 1, respond 2) | 1 | 5.3s |
| R8 사실 조회 | Planner·Worker (Worker LLM 끔) | answered | 0 | 4 (analyze 1, planner 1, respond 2) | 1 | 6.1s |
| T1 관측지 오타 | 단일 Agent | exhausted | 0 | 4 (analyze 1, plan 1, respond 2) | 2 | 7.1s |
| T1 관측지 오타 | Planner·Worker (Worker LLM 켬) | answered | 0 | 4 (analyze 1, worker 1, respond 2) | 6 | 9.5s |
| T1 관측지 오타 | Planner·Worker (Worker LLM 끔) | asked | 0 | 1 (analyze 1) | 2 | 3.2s |

## 구조별 평균

| 구조 | 평균 재계획 | 평균 LLM 호출 | 평균 응답 시간 | 추천·답변 성공 |
|---|---|---|---|---|
| 단일 Agent | 0.67 | 4.00 | 14.6s | 4/6 |
| Planner·Worker (Worker LLM 켬) | 0.67 | 3.33 | 13.5s | 5/6 |
| Planner·Worker (Worker LLM 끔) | 0.67 | 2.83 | 12.7s | 4/6 |

## 실행 흐름

**R1 한 번에 충족**
- 단일 Agent: `analyze → plan → execute → judge → targets → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → targets → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → targets → respond`

**R2 재계획**
- 단일 Agent: `analyze → plan → execute → judge → replan → execute → judge → targets → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → targets → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → targets → respond`

**R3 상한 도달**
- 단일 Agent: `analyze → plan → execute → judge → replan → execute → judge → replan → execute → judge → replan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → replan → planner → worker → verify → judge → respond`

**R4 예보 범위 밖**
- 단일 Agent: `analyze → plan → execute → judge → targets → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → targets → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → targets → respond`

**R8 사실 조회**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → judge → respond`

**T1 관측지 오타**
- 단일 Agent: `analyze → plan → execute → judge → respond`
- Planner·Worker (Worker LLM 켬): `analyze → planner → worker → verify → judge → targets → respond`
- Planner·Worker (Worker LLM 끔): `analyze → planner → worker → verify → planner → respond`

