"""F3021 Worker 의 실패 처리.

Worker 는 평소 LLM 없이 작업 목록대로 Tool 을 부른다. 다음 경우에만 LLM 으로 재시도 / 건너뜀 / 계획 변경 요청 중 하나를 고른다.
  - Tool 이 '인자를 고치면 결과가 달라질 수 있는 실패'(NO_RESULT, NO_ROUTE, INVALID_INPUT)를 돌려줬고
  - 고칠 수 있는(고정되지 않은) 인자가 남아 있을 때
치명적 실패(키 오류 등)·필수 인자 누락(MISSING_ARG)·고칠 인자가 없는 실패는 LLM 에게 넘기지 않는다.
재시도는 같은 Tool 로만, 상한(WORKER_MAX_RETRY) 안에서. 고정 인자를 바꾸려는 판단은 규칙으로 거부한다.
"""
from __future__ import annotations

import json

from ...config import env_int, env_str
from ..llm import LLMError, chat_json
from .common import call_tool

RECOVERABLE = {"NO_RESULT", "NO_ROUTE", "INVALID_INPUT"}

WORKER_SYSTEM = """너는 천체 관측 플래너 '별마중'의 Worker 다. Tool 호출이 실패했다. 인자를 고쳐 다시 부를지 판단한다.
고정 인자(fixed)는 사용자가 정한 값이라 절대 바꾸지 않는다. 바꿀 수 있는 인자만 고친다.
예: 관측지 이름 검색 결과가 없으면 오타를 고치거나 더 일반적인 이름으로 바꿔 볼 수 있다.
JSON 으로만 답한다: {"action": "retry" | "skip" | "request_replan", "args_patch": {바꿀 인자만}, "reason": "한 문장"}"""


def worker_llm_on() -> bool:
    return env_str("WORKER_LLM", "on") != "off"


def max_retry() -> int:
    return env_int("WORKER_MAX_RETRY", 2)


def recover(em, node: str, tool: str, args: dict, fixed: list[str], res: dict, rnd: int, memo: dict,
            task_id: str) -> tuple[dict, dict | None, list[dict]]:
    """실패한 호출을 처리한다. (최종 결과, Planner 에게 올릴 사유 또는 None, 시도 기록)"""
    attempts: list[dict] = []
    code = (res.get("error") or {}).get("code")
    modifiable = [k for k in args if k not in fixed]

    def escalate(reason: str) -> tuple[dict, dict, list[dict]]:
        esc = {"task_id": task_id, "tool": tool, "code": code, "reason": reason, "args": args, "fixed": fixed}
        em.emit("escalation", node, **esc)
        return res, esc, attempts

    if code not in RECOVERABLE:
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason=f"{code}: 인자를 고쳐도 결과가 같은 실패라 LLM 에 묻지 않음")
        return escalate("재시도로 해결할 수 없는 실패")
    if not modifiable:
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason="고칠 수 있는 인자가 없음 (모두 고정 인자)")
        return escalate("고칠 수 있는 인자가 없음")
    if not worker_llm_on():
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                reason="Worker LLM 판단 꺼짐 (WORKER_LLM=off)")
        return escalate("Worker LLM 꺼짐")

    cur_args = dict(args)
    while len(attempts) < max_retry():
        user = json.dumps({"tool": tool, "args": cur_args, "fixed": fixed, "error": res.get("error"),
                           "previous_attempts": attempts}, ensure_ascii=False)
        try:
            out = chat_json(WORKER_SYSTEM, user, em, node, "worker_failure_decision")
        except LLMError as e:
            em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="request_replan",
                    reason=f"LLM 판단 실패({e.code})")
            return escalate("Worker LLM 호출 실패")
        action = out.get("action")
        patch = {k: v for k, v in (out.get("args_patch") or {}).items() if k in args or k in modifiable}
        violated = [k for k in patch if k in fixed]
        if violated:
            em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="rule", action="rejected",
                    reason=f"고정 인자 변경 시도 거부: {violated}", llm_proposal=out)
            return escalate("고정 인자를 바꿔야만 해결 가능")
        em.emit("worker_decision", node, task_id=task_id, tool=tool, decided_by="llm", action=action,
                args_patch=patch, reason=out.get("reason"), attempt=len(attempts) + 1)
        if action == "retry" and patch:
            cur_args = {**cur_args, **patch}
            res = call_tool(em, node, tool, cur_args, rnd, memo, task_id=f"{task_id}#retry{len(attempts) + 1}")
            attempts.append({"args_patch": patch, "ok": res["ok"], "code": (res.get("error") or {}).get("code")})
            if res["ok"]:
                return res, None, attempts
            code = res["error"]["code"]
            if code not in RECOVERABLE:
                return escalate("재시도 중 다른 실패")
            continue
        if action == "skip":
            return res, None, attempts
        return escalate(out.get("reason") or "계획 변경 요청")
    return escalate(f"재시도 상한({max_retry()}회) 도달")
