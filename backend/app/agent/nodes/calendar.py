"""F3023 캘린더 등록. 계획 식별자만 Tool 에 넘기고, 제목·시각은 Tool 이 저장소에서 읽는다."""
from __future__ import annotations

from .common import call_tool, fatal_from, traced


@traced("calendar")
def calendar(state: dict, config, em) -> dict:
    plan_id = state.get("calendar_plan_id")
    em.emit("plan_corrected", "calendar", before=[], after=["register_calendar"],
            fixes=[f"캘린더 등록 요청 → register_calendar(plan_id={plan_id})"])
    res = call_tool(em, "calendar", "register_calendar", {"plan_id": plan_id}, 0, state.get("tool_memo"))
    if not res["ok"] and fatal_from(res, "register_calendar"):
        return {"fatal": fatal_from(res, "register_calendar")}
    return {"calendar_result": {k: res.get(k) for k in ("ok", "data", "error", "meta")},
            "plan": [{"tool": "register_calendar", "purpose": "저장한 계획을 캘린더에 등록"}]}
