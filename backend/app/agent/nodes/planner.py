"""F3021 Planner — 사용자 요청을 작업 목록으로 분해하고, Worker 보고·로깅 Agent 검증을 재계획에 반영한다.

LLM 호출 조건 (규칙으로 판단할 수 없을 때만):
  - 사실 조회(FACT): 어떤 Tool 이 필요한지 질문마다 달라 LLM 이 Tool 설명을 보고 고른다
  - Worker 가 해결하지 못한 실패 중 규칙에 없는 경우: 사용자에게 물을지 / 그 작업 없이 계속할지
LLM 을 부르지 않는 경우:
  - 관측 계획(PLAN): 필요한 Tool 과 순서가 정해져 있어 규칙으로 작업 목록을 만든다
  - 재계획 전략 선택 (judge 의 규칙), 지목한 관측지를 못 찾은 경우(되묻기), 로깅 Agent 이상 판정(작업 목록 재구성)
"""
from __future__ import annotations

import json

from ..llm import LLMError, chat_json
from .common import TOOL_PURPOSE, max_replan, traced
from .plan import build_exec, choose_tools_llm, missing_location, rule_plan, validate_plan

PLANNER_ESC_SYSTEM = """너는 천체 관측 플래너 '별마중'의 Planner 다. Worker 가 해결하지 못한 Tool 실패 보고를 받았다.
사용자에게 다시 물어야 하는지(ask_user), 그 작업 결과 없이 나머지로 계속 진행할지(continue) 고른다.
JSON 으로만 답한다: {"action": "ask_user" | "continue", "reason": "한 문장"}"""


def make_tasks(tools: list[str], cond: dict, ex: dict, message: str) -> list[dict]:
    """작업 목록. args 는 Planner 가 정한 값, fixed 는 사용자 조건으로 고정한 인자 (Worker 가 바꿀 수 없음)."""
    tasks = []

    def add(tool, args, fixed, for_each=None):
        tasks.append({"task_id": f"t{len(tasks) + 1}", "tool": tool, "purpose": TOOL_PURPOSE.get(tool, ""),
                      "for_each": for_each, "args": {k: v for k, v in args.items() if v is not None}, "fixed": fixed})

    for t in tools:
        if t == "search_astro_guide":
            add(t, {"query": message[:200], "k": 4}, [])
        elif t == "get_astro_events":
            add(t, {"keyword": "유성우" if cond.get("goal") == "meteor" else None}, [])
        elif t == "search_observation_sites":
            fixed = ["exclude_ids"]
            if cond.get("origin"):
                fixed += ["origin_lat", "origin_lon"]
            if cond.get("max_km"):
                fixed.append("max_km")
            add(t, {"query": ex["query"], "min_km": ex.get("min_km"), "max_km": ex.get("max_km"),
                    "observatory_only": ex["observatory_only"], "exclude_ids": ex["exclude_ids"], "size": ex["site_size"],
                    "origin": cond.get("origin")}, fixed)
        elif t == "get_dark_windows":
            add(t, {"dates": ex.get("nights"), "moon_policy": ex["moon_policy"]},
                ["lat", "lon"] + (["dates"] if ex.get("nights_fixed") else []), for_each="관측지")
        elif t == "get_sky_forecast":
            add(t, {}, ["lat", "lon", "date"], for_each="관측지 × 밤")
        elif t == "get_drive_time":
            add(t, {"return_by": cond.get("return_by"), "depart_after": cond.get("depart_after")},
                ["from_lat", "from_lon", "to_lat", "to_lon", "depart_at"], for_each="관측지 × 밤")
        elif t == "get_schedule":
            add(t, {}, ["date"], for_each="밤")
        elif t == "get_sky_targets":
            # 관측 계획은 판단이 끝난 뒤 추천 후보의 관측 구간으로, 사실 조회는 밤마다 어두운 시간으로 수행
            add(t, {}, ["lat", "lon", "start", "end"], for_each="추천 후보 (사실 조회는 관측지 × 밤)")
    return tasks


@traced("planner")
def planner(state: dict, config, em) -> dict:
    intent, cond, msg = state["intent"], state["conditions"], state["message"]
    update: dict = {"route_next": None}

    # 1) Worker 가 스스로 해결하지 못한 실패 -> 재계획에 반영
    esc = state.get("escalations") or []
    if esc:
        e = esc[0]
        if e["tool"] == "search_observation_sites" and cond.get("site_name"):
            em.emit("planner_decision", "planner", decided_by="rule", action="ask_user", escalation=e,
                    reason="사용자가 지목한 관측지를 찾지 못해 되묻기")
            return {"missing": ["site_not_found"], "escalations": []}
        try:
            out = chat_json(PLANNER_ESC_SYSTEM, json.dumps(esc, ensure_ascii=False, default=str), em, "planner",
                            "escalation_decision")
            action, reason, by = out.get("action"), out.get("reason"), "llm"
        except LLMError:
            action, reason, by = "continue", "LLM 판단 실패 → 나머지 결과로 계속", "rule"
        em.emit("planner_decision", "planner", decided_by=by, action=action, escalation=e, reason=reason)
        if action == "ask_user":
            return {"missing": ["worker_failed"], "escalations": []}
        return {"escalations": [], "route_next": "judge"}

    # 2) 로깅 Agent 가 이상으로 판정 -> 작업 목록 재구성 (이번 라운드 결과는 버리고 다시 수행)
    ver = state.get("verification") or {}
    if ver.get("verdict") == "이상" and not state.get("rebuilt_by_verification") and state.get("exec"):
        ex = dict(state["exec"])
        ex["exclude_ids"] = [i for i in ex["exclude_ids"] if i not in {s["site_id"] for s in ex.get("last_sites", [])}]
        site_runs = [r for r in state.get("site_runs", []) if r["round"] != ex["round"]]
        final = [p["tool"] for p in state["plan"]]
        tasks = make_tasks(final, cond, ex, msg)
        count = state.get("replan_count", 0) + 1
        entry = {"round": ex["round"], "cause": "verification", "cause_label": "로깅 Agent 이상 판정",
                 "strategy": "rebuild_tasks", "strategy_label": "작업 목록 재구성 (" + ", ".join(ver.get("warnings", [])) + ")",
                 "change": {"warnings": ver.get("warnings", [])}}
        em.emit("replan", "planner", replan_count=count, decided_by="rule", **entry)
        em.emit("task_list", "planner", round=ex["round"], tasks=tasks, decided_by="rule", reason="로깅 Agent 이상 판정으로 재구성")
        return {"exec": ex, "site_runs": site_runs, "task_list": tasks, "rebuilt_by_verification": True,
                "replan_count": count, "replan_history": [*state.get("replan_history", []), entry]}

    # 3) 첫 계획 또는 judge 의 재계획(실행 파라미터는 replan 노드가 이미 바꿈)
    if state.get("exec") is None:
        if intent == "FACT":
            try:
                chosen, source, reason = choose_tools_llm(state, em, "planner")
            except LLMError as e:
                return {"fatal": {"code": e.code, "message": e.message, "source": "LLM"}}
        else:
            chosen, source, reason = rule_plan(intent, cond, msg), "rule", "관측 계획은 필요한 Tool 이 정해져 있어 규칙으로 구성"
        final, fixes = validate_plan(intent, cond, chosen)
        if fixes:
            em.emit("plan_corrected", "planner", before=chosen, after=final, fixes=fixes)
        missing = missing_location(intent, cond, final)
        exclude = state["memory"].get("seen_site_ids", []) if state.get("exclude_previous_sites") else []
        ex, criteria = build_exec(cond, exclude)
        if intent == "FACT":
            ex["min_km"], criteria = None, []
        ex["criteria"] = criteria
        update.update(plan=[{"tool": t, "purpose": TOOL_PURPOSE.get(t, "")} for t in final], plan_source=source,
                      missing=missing)
    else:
        ex = state["exec"]
        final, source, reason = [p["tool"] for p in state["plan"]], "rule", "재계획: 바뀐 실행 조건으로 작업 목록 재구성"

    tasks = make_tasks(final, cond, ex, msg)
    em.emit("task_list", "planner", round=ex["round"], tasks=tasks, decided_by=source, reason=reason,
            llm_used=source == "llm")
    update.update(exec=ex, task_list=tasks)
    return update


def route_after_planner(state: dict) -> str:
    if state.get("fatal") or state.get("missing"):
        return "respond"
    if state.get("route_next") == "judge":
        return "judge"
    return "worker"


@traced("verify")
def verify(state: dict, config, em) -> dict:
    """로깅 Agent 의 규칙 판정으로 Worker 수행 결과를 검증한다 (LLM 없음)."""
    from ...logging_agent.agent import logging_agent

    last_tasks = max((e["seq"] for e in em.trace if e["type"] == "task_list"), default=0)
    window = [e for e in em.trace if e["seq"] >= last_tasks]
    res = logging_agent.verify_live(window)
    warnings = [w["rule"] for w in res["warnings"]]
    em.emit("verification", "verify", verifier="logging_agent", verdict=res["verdict"], warnings=warnings,
            unknown_rules=res.get("unknown_rules", []))
    return {"verification": {"verdict": res["verdict"], "warnings": warnings}}


def route_after_verify(state: dict) -> str:
    ver = state.get("verification") or {}
    if ver.get("verdict") == "이상" and not state.get("rebuilt_by_verification") \
            and state.get("replan_count", 0) < max_replan():
        return "planner"
    if state.get("escalations"):
        return "planner"
    return "judge"
