"""F3005 사용자 요청 분석 — 의도 분류와 조건 추출 (LLM), 형식 검사·되묻기 판단 (규칙)."""
from __future__ import annotations

from ...config import now_kst
from ..conditions import merge, sanitize
from ..llm import LLMError, chat_json
from ..prompts import ANALYZE_SYSTEM, WEEKDAYS, analyze_user, calendar_hint
from .common import traced

INTENTS = ("PLAN", "FACT", "SAVE", "CALENDAR", "CHAT")


@traced("analyze")
def analyze(state: dict, config, em) -> dict:
    mem = state["memory"]
    now = now_kst()
    system = ANALYZE_SYSTEM.format(now=f"{now:%Y-%m-%d}({WEEKDAYS[now.weekday()]}) {now:%H:%M}",
                                   calendar=calendar_hint(now))
    try:
        out = chat_json(system, analyze_user(state["message"], mem), em, "analyze", "intent_and_conditions")
    except LLMError as e:
        return {"fatal": {"code": e.code, "message": e.message, "source": "LLM"}}

    intent = out.get("intent") if out.get("intent") in INTENTS else "CHAT"
    changes, warnings = sanitize(out.get("changes") or {})
    prev = mem.get("conditions", {})
    if intent in ("PLAN", "FACT"):
        cond = merge(prev, changes, out.get("clear_fields") or [], bool(out.get("reset")) and intent == "PLAN")
    else:
        cond = dict(prev)

    # 되묻기: Tool 을 부르기 전에 계산의 시작점이 없는 경우 (규칙)
    missing: list[str] = []
    if intent == "PLAN":
        if out.get("unclear_dates") and not cond.get("nights"):
            missing.append("nights")
        if (cond.get("return_by") or cond.get("depart_after")) and not cond.get("origin"):
            missing.append("origin")
        if not any(cond.get(k) for k in ("origin", "site_name", "region")):
            missing.append("origin_or_site")
    save_choice = out.get("save_choice")
    if intent == "SAVE":
        if not mem.get("last_candidates"):
            missing.append("candidates")
        elif not isinstance(save_choice, int):
            save_choice = 1 if len(mem["last_candidates"]) == 1 else None
            if save_choice is None:
                missing.append("save_choice")

    calendar_plan_id = out.get("calendar_plan_id") if isinstance(out.get("calendar_plan_id"), int) else None
    if intent == "CALENDAR":
        calendar_plan_id = calendar_plan_id or mem.get("last_plan_id")
        if not calendar_plan_id:
            missing.append("plan_for_calendar")

    em.emit("llm_decision", "analyze", kind="intent", decision=intent, reason=out.get("reason"),
            changes=changes, cleared=out.get("clear_fields") or [], reset=bool(out.get("reset")),
            exclude_previous_sites=bool(out.get("exclude_previous_sites")), missing=missing, warnings=warnings)
    return {
        "intent": intent,
        "intent_reason": out.get("reason", ""),
        "conditions": cond,
        "condition_changes": changes,
        "missing": missing,
        "save_choice": save_choice,
        "calendar_plan_id": calendar_plan_id,
        "exclude_previous_sites": bool(out.get("exclude_previous_sites")),
        "notes": warnings,
    }


def route_after_analyze(state: dict) -> str:
    if state.get("fatal") or state.get("missing") or state.get("intent") == "CHAT":
        return "respond"
    if state.get("intent") == "SAVE":
        return "save"
    if state.get("intent") == "CALENDAR":
        return "calendar"
    return "plan"
