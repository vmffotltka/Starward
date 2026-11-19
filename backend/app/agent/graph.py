"""메인 Agent 실행 흐름 (LangGraph).

analyze ─┬─(CHAT/되묻기/오류)──────────────────────────────────────────▶ respond
         ├─(SAVE)──▶ save ────────────────────────────────────────────▶ respond
         └─▶ plan ──▶ execute ──▶ judge ─(충족/재계획 불가)──▶ targets ──▶ respond
                        ▲             │                      (추천 후보의 볼거리)
                        └── replan ◀──┘ (충족 후보 0, 재계획 가능, 상한 미만)
"""
from __future__ import annotations

import sys
import time
import uuid

from langgraph.graph import END, START, StateGraph

from ..events.bus import RunEmitter
from . import memory
from .conditions import grouped
from .llm import model_name
from .nodes.analyze import analyze, route_after_analyze
from .nodes.calendar import calendar
from ..config import env_str
from .nodes.execute import execute, route_after_execute, route_after_worker, worker
from .nodes.planner import planner, route_after_planner, route_after_verify, verify
from .nodes.judge import judge_node, replan, route_after_judge
from .nodes.plan import plan, route_after_plan
from .nodes.respond import respond, save
from .nodes.targets import targets
from .state import AgentState
from .suggest import follow_ups


def build_graph():
    g = StateGraph(AgentState)
    g.add_node("analyze", analyze)
    g.add_node("plan", plan)
    g.add_node("execute", execute)
    g.add_node("judge", judge_node)
    g.add_node("targets", targets)
    g.add_node("replan", replan)
    g.add_node("save", save)
    g.add_node("calendar", calendar)
    g.add_node("respond", respond)

    g.add_edge(START, "analyze")
    g.add_conditional_edges("analyze", route_after_analyze, ["plan", "save", "calendar", "respond"])
    g.add_edge("calendar", "respond")
    g.add_conditional_edges("plan", route_after_plan, ["execute", "respond"])
    g.add_conditional_edges("execute", route_after_execute, ["judge", "respond"])
    g.add_conditional_edges("judge", route_after_judge, ["replan", "targets", "respond"])
    g.add_edge("targets", "respond")
    g.add_edge("replan", "execute")
    g.add_edge("save", "respond")
    g.add_edge("respond", END)
    return g.compile()


def build_planner_worker_graph():
    """F3021 Planner·Worker 구조.

    analyze ─▶ planner ─▶ worker ─▶ verify(로깅 Agent 규칙 검증) ─▶ judge ─▶ targets ─▶ respond
                  ▲                    │ 이상/보고                    │ 재계획
                  └────────────────────┴─────────── replan ◀─────────┘
    """
    g = StateGraph(AgentState)
    for name, fn in (("analyze", analyze), ("planner", planner), ("worker", worker), ("verify", verify),
                     ("judge", judge_node), ("targets", targets), ("replan", replan), ("save", save),
                     ("calendar", calendar), ("respond", respond)):
        g.add_node(name, fn)
    g.add_edge(START, "analyze")
    g.add_conditional_edges("analyze", route_after_analyze,
                            {"plan": "planner", "save": "save", "calendar": "calendar", "respond": "respond"})
    g.add_conditional_edges("planner", route_after_planner, ["worker", "judge", "respond"])
    g.add_conditional_edges("worker", route_after_worker, ["verify", "respond"])
    g.add_conditional_edges("verify", route_after_verify, ["planner", "judge"])
    g.add_conditional_edges("judge", route_after_judge, ["replan", "targets", "respond"])
    g.add_edge("targets", "respond")
    g.add_edge("replan", "planner")
    g.add_edge("save", "respond")
    g.add_edge("calendar", "respond")
    g.add_edge("respond", END)
    return g.compile()


GRAPH = build_graph()
GRAPH_PW = build_planner_worker_graph()


def agent_mode() -> str:
    return "planner_worker" if env_str("AGENT_MODE", "single") == "planner_worker" else "single"


def _ui_candidates(state: dict) -> list[dict]:
    rec_no = {c["candidate_id"]: c["no"] for c in state.get("memory_candidates", [])}
    out = []
    for c in state.get("candidates", []):
        out.append({**{k: c[k] for k in ("candidate_id", "round", "night", "status", "status_label", "cause", "observe",
                                         "observe_minutes", "clear_minutes", "dark", "moon_up", "leave_by", "arrive_at",
                                         "travel", "reasons", "notes", "goal", "goal_label", "min_observe_min")},
                    "site": c["site"], "weather": c["weather"], "busy": c.get("busy", []),
                    "targets": c.get("targets"), "targets_moon": c.get("targets_moon"), "origin": c.get("origin"),
                    "requested": c.get("requested"),
                    "no": rec_no.get(c["candidate_id"])})
    return out


def _llm_by_node(trace: list[dict]) -> dict:
    out: dict[str, int] = {}
    for e in trace:
        if e["type"] == "llm_call":
            out[e["node"]] = out.get(e["node"], 0) + 1
    return out


def run_turn(session_id: str | None, message: str) -> dict:
    """대화 요청 1건 처리. 이벤트는 버스로 발행되고(구독 여부와 무관), trace 로도 함께 돌려준다."""
    session_id = session_id or uuid.uuid4().hex[:12]
    em = RunEmitter(session_id)
    mem = memory.load(session_id)
    t0 = time.perf_counter()
    mode = agent_mode()
    em.emit("run_start", None, message=message, model=model_name(), agent_mode=mode)

    # 로깅 Agent 가 같은 세션의 직전 실행에 남긴 판정을 참조한다 (F3020)
    last_eval = None
    try:
        from ..storage import evaluations
        ev = evaluations.latest_for_session(session_id)
        if ev:
            last_eval = {"run_id": ev["run_id"], "verdict": ev["verdict"],
                         "warnings": [w["rule"] for w in ev["result"].get("warnings", [])],
                         "diagnosis": (ev.get("diagnosis") or {}).get("diagnosis")}
            em.emit("evaluation_referenced", None, **last_eval)
    except Exception:  # noqa: BLE001 - 판정 저장소 문제로 대화가 막히지 않게
        pass

    init: AgentState = {
        "session_id": session_id, "run_id": em.run_id, "message": message, "memory": mem,
        "errors": [], "site_runs": [], "extra": {}, "candidates": [], "notes": [], "tool_memo": {},
        "replan_count": 0, "replan_history": [], "used_strategies": [], "missing": [],
        "last_evaluation": last_eval, "agent_mode": mode,
    }
    try:
        graph = GRAPH_PW if mode == "planner_worker" else GRAPH
        final = graph.invoke(init, config={"configurable": {"emitter": em}, "recursion_limit": 80})
    except Exception as e:  # noqa: BLE001 - 어떤 경우에도 응답은 돌려준다
        print(f"[agent] 실행 오류: {type(e).__name__}: {e}", file=sys.stderr)   # 상세는 서버 로그로만 (NF3002)
        em.emit("run_error", None, error=type(e).__name__)
        final = {**init, "status": "error", "reply": "처리 중 오류가 발생했어요. 잠시 후 다시 시도해 주세요."}

    # 대화 맥락 갱신 (F3010) — Tool 원본 응답은 남기지 않는다
    intent = final.get("intent")
    if intent == "PLAN" and final.get("status") != "error":
        mem["conditions"] = final.get("conditions", mem["conditions"])
        if final.get("memory_candidates") is not None:
            mem["last_candidates"] = final["memory_candidates"]
        if final.get("exec"):
            mem["seen_site_ids"] = final["exec"].get("exclude_ids", [])
    if final.get("saved_plan"):
        mem["last_plan_id"] = final["saved_plan"]["id"]
    mem["history"] = [*mem.get("history", []), {"role": "user", "content": message},
                      {"role": "assistant", "content": (final.get("reply") or "")[:600]}]
    memory.save(session_id, mem)

    elapsed = round((time.perf_counter() - t0) * 1000)
    em.emit("run_end", None, status=final.get("status"), intent=intent, replan_count=final.get("replan_count", 0),
            elapsed_ms=elapsed, llm_calls=em.llm_calls, tool_calls=em.tool_calls)
    result = {
        "session_id": session_id,
        "run_id": em.run_id,
        "intent": intent,
        "status": final.get("status"),
        "reply": final.get("reply"),
        "conditions": grouped(final.get("conditions") or {}),
        "plan": final.get("plan", []),
        "candidates": _ui_candidates(final),
        "replan_count": final.get("replan_count", 0),
        "replan_history": final.get("replan_history", []),
        "saved_plan": final.get("saved_plan"),
        "overlaps": final.get("overlaps", []),
        "errors": [{k: e.get(k) for k in ("tool", "step", "code", "message", "site", "night")} for e in final.get("errors", [])],
        "agent_mode": mode,
        "task_list": final.get("task_list", []),
        "suggestions": follow_ups(final),
        "sky_targets": [{"place": r["site"]["name"], "date": d, "window": v["window"], "targets": v["targets"]}
                        for r in final.get("site_runs", []) for d, v in (r.get("targets") or {}).items()][:3],
        "metrics": {"elapsed_ms": elapsed, "llm_calls": em.llm_calls, "tool_calls": em.tool_calls,
                    "llm_calls_by_node": _llm_by_node(em.trace)},
        "trace": em.trace,
    }
    # 대화 목록·다시 보기용 저장 (실패해도 응답은 그대로)
    try:
        from ..storage import conversations
        conversations.save_turn(session_id, message, result, memory.load(session_id))
    except Exception as e:  # noqa: BLE001
        print(f"[agent] 대화 저장 실패: {type(e).__name__}", file=sys.stderr)
    return result
