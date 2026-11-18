"""메인 Agent 상태 (단계 사이에 전달되는 값)."""
from __future__ import annotations

from typing import Any, TypedDict


class AgentState(TypedDict, total=False):
    # 입력
    session_id: str
    run_id: str
    message: str
    memory: dict                 # 이전 턴까지의 맥락 (memory.py)

    # analyze
    intent: str                  # PLAN | FACT | SAVE | CHAT
    intent_reason: str
    conditions: dict             # 병합된 조건
    condition_changes: dict      # 이번 요청에서 바뀐 조건만
    missing: list[str]           # 되묻기가 필요한 항목
    save_choice: int | None
    calendar_plan_id: int | None
    calendar_result: dict | None
    exclude_previous_sites: bool

    # Planner·Worker 구조 (F3021)
    agent_mode: str              # single | planner_worker
    task_list: list[dict]        # Planner -> Worker 작업 목록 (task_id, tool, args, fixed, for_each)
    worker_report: dict          # Worker -> Planner 수행 결과
    escalations: list[dict]      # Worker 가 스스로 해결하지 못한 실패
    verification: dict           # 로깅 Agent 의 실행 중 검증 결과
    rebuilt_by_verification: bool
    route_next: str | None

    # plan / replan
    plan: list[dict]             # [{tool, purpose}]
    plan_source: str             # llm | rule
    exec: dict                   # 실행 파라미터 (관측지 검색 조건, moon_policy, nights, round ...)

    # execute
    origin: dict | None          # 출발지 좌표
    site_runs: list[dict]        # 관측지별 Tool 결과 묶음 (라운드 표시)
    extra: dict                  # FACT 등 판단 없이 응답에 쓰는 Tool 결과 요약
    errors: list[dict]           # Tool 실패 기록 (단계 진행은 계속)
    tool_memo: dict              # 이번 실행에서 이미 확보한 Tool 결과 (같은 인자 재호출 방지)
    last_evaluation: dict | None # 로깅 Agent 가 직전 실행에 남긴 판정 (F3020)

    # judge / replan
    candidates: list[dict]
    need_replan: bool
    replan_count: int
    replan_history: list[dict]
    used_strategies: list[str]
    stop_reason: str | None

    # 결과
    fatal: dict | None           # 다시 해도 같은 실패 (키 누락 등)
    status: str                  # answered | partial | asked | limit_reached | exhausted | saved | chat | error
    reply: str
    saved_plan: dict | None
    overlaps: list[dict]
    notes: list[str]
    memory_candidates: list[dict]  # 응답에 번호를 붙여 제시한 후보 요약 (맥락에 저장)
    payload: dict                  # 응답 생성에 쓴 계산 결과
    suggestions: list[str]         # 후속 질문 (LLM 이 만들고 규칙으로 거름, 실패하면 규칙 제안)
    extra_state: Any
