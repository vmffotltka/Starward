"""F3020 이상 징후 판단.

- 판정: 규칙으로만 한다 (LLM 없음). 이벤트를 대조하고 횟수를 센다.
- 근거 이벤트가 없으면 '이상 없음'이 아니라 '판정 불가'로 남긴다.
- 진단: 경고가 하나라도 있는 실행에만 LLM 이 실행 기록을 읽고 원인을 3문장 이내로 쓴다.
  진단은 판정과 따로 저장하며 경고 수에 섞지 않는다. 진단이 실패해도 판정은 그대로 남는다.
"""
from __future__ import annotations

import json
from collections import Counter, defaultdict

VERDICT_OK, VERDICT_WARN, VERDICT_UNKNOWN = "정상", "이상", "판정 불가"

RULE_LABEL = {
    "repeat_call": "같은 Tool 을 같은 입력으로 반복 호출",
    "excessive_replan": "재계획 과다 (상한 도달 또는 같은 전략 반복)",
    "unplanned_call": "계획에 없던 Tool 호출",
    "unanswered_call": "응답 없는 Tool 호출",
    "response_mismatch": "LLM 응답이 계산 결과와 불일치",
}


def _key(p: dict) -> str:
    return p.get("tool", "") + "|" + json.dumps(p.get("args"), sort_keys=True, ensure_ascii=False, default=str)


def planned_tools(events: list[dict]) -> set[str] | None:
    """실행 기록에서 '계획'을 복원한다. 계획 이벤트가 없으면 None (판정 불가)."""
    plan = None
    for e in events:
        p = e.get("payload") or {}
        if e["type"] == "llm_decision" and p.get("kind") == "plan":
            plan = set(p.get("decision") or [])
        elif e["type"] == "plan_corrected":
            plan = set(p.get("after") or [])
        elif e["type"] == "task_list":                     # Planner·Worker 구조 (F3021)
            plan = (plan or set()) | {t["tool"] for t in p.get("tasks", [])}
    return plan


def evaluate(events: list[dict], max_replan: int, partial: bool = False) -> dict:
    """partial=True 는 실행 도중 검증 (Planner·Worker 구조의 verify 단계): 시작·종료 이벤트를 요구하지 않는다."""
    events = sorted(events, key=lambda e: e["seq"])
    types = Counter(e["type"] for e in events)
    rules: dict[str, dict] = {}

    if not partial and (not types.get("run_start") or not types.get("run_end")):
        return {"verdict": VERDICT_UNKNOWN, "warnings": [], "rules": {},
                "reason": "실행 시작·종료 이벤트가 없어 판정할 근거가 없음", "event_count": len(events)}

    calls = [e for e in events if e["type"] == "tool_call"]
    results = [e for e in events if e["type"] == "tool_result"]

    # R1 같은 Tool·같은 입력 반복 호출 (재사용 이벤트는 호출이 아니므로 제외, Worker 재시도는 입력이 달라 제외됨)
    groups = defaultdict(list)
    for e in calls:
        groups[_key(e["payload"])].append(e["seq"])
    dup = {k: v for k, v in groups.items() if len(v) > 1}
    rules["repeat_call"] = {"status": "warn" if dup else "pass",
                            "detail": [{"call": k[:160], "count": len(v), "seqs": v} for k, v in dup.items()]}

    # R2 재계획 과다
    replans = [e for e in events if e["type"] == "replan"]
    strategies = Counter(e["payload"].get("strategy") for e in replans)
    limit_hit = any(e["type"] == "replan_stop" and e["payload"].get("reason") == "limit" for e in events)
    repeated_strategy = [s for s, n in strategies.items() if n > 1]
    status = "warn" if (limit_hit or len(replans) >= max_replan or repeated_strategy) else "pass"
    rules["excessive_replan"] = {"status": status, "detail": {"replan_count": len(replans), "max": max_replan,
                                                              "limit_hit": limit_hit, "repeated_strategy": repeated_strategy,
                                                              "seqs": [e["seq"] for e in replans]}}

    # R3 계획에 없던 Tool 호출
    plan = planned_tools(events)
    if calls and plan is None:
        rules["unplanned_call"] = {"status": "unknown", "detail": "Tool 호출은 있는데 계획 이벤트가 없음"}
    else:
        extra = [{"tool": e["payload"]["tool"], "seq": e["seq"]} for e in calls if e["payload"]["tool"] not in (plan or set())]
        rules["unplanned_call"] = {"status": "warn" if extra else "pass", "detail": extra, "plan": sorted(plan or [])}

    # R4 응답 없는 호출
    c_cnt = Counter(e["payload"]["tool"] for e in calls)
    r_cnt = Counter(e["payload"]["tool"] for e in results)
    missing = {t: c_cnt[t] - r_cnt.get(t, 0) for t in c_cnt if c_cnt[t] > r_cnt.get(t, 0)}
    rules["unanswered_call"] = {"status": "warn" if missing else "pass", "detail": missing}

    # R5 응답 불일치 (respond 의 안전장치가 LLM 응답을 버린 경우)
    rej = [e["seq"] for e in events if e["type"] == "llm_output_rejected"]
    rules["response_mismatch"] = {"status": "warn" if rej else "pass", "detail": rej}

    warnings = [{"rule": r, "label": RULE_LABEL[r], "detail": v["detail"]} for r, v in rules.items() if v["status"] == "warn"]
    unknown = [r for r, v in rules.items() if v["status"] == "unknown"]
    if warnings:
        verdict = VERDICT_WARN
    elif unknown:
        verdict = VERDICT_UNKNOWN
    else:
        verdict = VERDICT_OK
    return {"verdict": verdict, "warnings": warnings, "warning_count": len(warnings), "unknown_rules": unknown,
            "rules": rules, "event_count": len(events)}


DIAG_SYSTEM = """너는 Agent 실행 기록을 검토하는 로깅 Agent 다. 규칙 판정에서 경고가 나온 실행의 원인을 진단한다.
원인이 어느 쪽인지(메인 Agent 의 계획·실행·판단 / Planner / Worker / Tool·외부 API / 사용자 입력)와 무엇을 고치면 되는지
한국어 3문장 이내로 쓴다. 기록에 없는 사실은 추측하지 않는다. JSON 으로 답한다: {"side": "...", "diagnosis": "..."}"""


def condense(events: list[dict]) -> list[str]:
    out = []
    for e in sorted(events, key=lambda x: x["seq"]):
        p = e.get("payload") or {}
        t = e["type"]
        if t in ("node_start", "llm_call"):
            continue
        if t == "tool_call":
            out.append(f'#{e["seq"]} call {p.get("tool")} r{p.get("round")} {json.dumps(p.get("args"), ensure_ascii=False)[:120]}')
        elif t == "tool_result":
            out.append(f'#{e["seq"]} result {p.get("tool")} {"ok" if p.get("ok") else (p.get("error") or {}).get("code")}')
        elif t in ("llm_decision", "replan", "replan_stop", "plan_corrected", "task_list", "worker_decision",
                   "escalation", "llm_output_rejected", "tool_reused", "verification"):
            short = {k: v for k, v in p.items() if k not in ("data", "tasks")}
            out.append(f'#{e["seq"]} {t} {json.dumps(short, ensure_ascii=False)[:200]}')
        elif t in ("node_end", "run_end", "run_start"):
            out.append(f'#{e["seq"]} {t} {e.get("node") or ""} {json.dumps(p.get("summary") or {k: p.get(k) for k in ("status", "message")}, ensure_ascii=False)[:120]}')
    return out[:120]


def diagnose(events: list[dict], verdict: dict, emitter=None) -> dict:
    """경고가 있는 실행에만 호출. 실패해도 예외를 내지 않고 오류를 돌려준다."""
    from ..agent.llm import LLMError, chat_json

    user = ("[규칙 판정]\n" + json.dumps(verdict["warnings"], ensure_ascii=False)[:3000]
            + "\n\n[실행 기록 요약]\n" + "\n".join(condense(events)))
    try:
        out = chat_json(DIAG_SYSTEM, user, emitter, "logging_agent", "diagnosis")
        return {"ok": True, "side": out.get("side"), "diagnosis": out.get("diagnosis")}
    except LLMError as e:
        return {"ok": False, "error": e.code}
