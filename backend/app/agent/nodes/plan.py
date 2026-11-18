"""F3006 작업 계획 수립 — LLM 이 Tool 설명을 보고 고르고, 규칙이 의존성·불필요 Tool 을 바로잡는다."""
from __future__ import annotations

import re

from ...calendar_sync.providers import enabled as calendar_enabled
from ...tools import registry
from ..llm import LLMError, chat_json
from ..prompts import PLAN_SYSTEM, plan_user
from .common import COORD_TOOLS, FATAL_CODES, MAX_SITES, TOOL_ORDER, TOOL_PURPOSE, dark_min_km, traced


def rule_plan(intent: str, cond: dict, message: str) -> list[str]:
    """LLM 계획이 실패했을 때의 규칙 계획."""
    if intent == "PLAN":
        return ["search_observation_sites", "get_dark_windows", "get_sky_forecast", "get_drive_time", "get_sky_targets"]
    tools = []
    if re.search(r"보여|볼 수|볼만|뭐 보|별자리|행성|성운|성단|은하", message):
        tools.append("get_sky_targets")
    if re.search(r"왜|원리|뭐야|무엇|어떻게|준비물|요령|뜻", message):
        tools.append("search_astro_guide")
    if re.search(r"유성우|현상|근접|합삭|보름|식", message) and "search_astro_guide" not in tools:
        tools.append("get_astro_events")
    if re.search(r"월출|월몰|일출|일몰|박명|달", message):
        tools.append("get_dark_windows")
    if re.search(r"날씨|구름|비|맑", message):
        tools.append("get_sky_forecast")
    return tools


def validate_plan(intent: str, cond: dict, chosen: list[str]) -> tuple[list[str], list[str]]:
    """규칙으로 계획을 바로잡는다. (필수 Tool 추가, 쓸 수 없는 Tool 제거, 순서 정렬)"""
    tools = [t for t in dict.fromkeys(chosen) if registry.get(t)]
    fixes = []
    if intent == "PLAN":
        for t in ("search_observation_sites", "get_dark_windows", "get_sky_forecast"):
            if t not in tools:
                tools.append(t)
                fixes.append(f"관측 계획에는 {t} 가 필요해 추가")
        if "get_sky_targets" not in tools:
            tools.append("get_sky_targets")
            fixes.append("추천 후보마다 그 시간에 볼 수 있는 천체를 알려 주려고 get_sky_targets 추가")
    if "get_sky_targets" in tools and "get_dark_windows" not in tools:
        tools.append("get_dark_windows")
        fixes.append("볼거리를 계산할 관측 시간대(어두운 시간)가 필요해 get_dark_windows 추가")
        need_drive = bool(cond.get("origin") and (cond.get("return_by") or cond.get("depart_after")))
        if need_drive and "get_drive_time" not in tools:
            tools.append("get_drive_time")
            fixes.append("출발지와 시간 제약이 있어 get_drive_time 추가")
        if cond.get("goal") == "meteor" and not cond.get("nights") and "get_astro_events" not in tools:
            tools.append("get_astro_events")
            fixes.append("유성우 날짜를 정하지 않아 get_astro_events 추가")
    if intent == "FACT" and "search_observation_sites" in tools and not cond.get("site_name") \
            and any(cond.get(k) for k in ("origin", "region")) and "천문대" not in str(cond):
        tools.remove("search_observation_sites")
        fixes.append("사실 조회는 사용자가 말한 지역의 좌표로 충분해 관측지 검색 제외")
    if intent == "PLAN" and calendar_enabled() and "get_schedule" not in tools:
        tools.append("get_schedule")
        fixes.append("그 밤의 다른 일정을 제약에 반영하려고 get_schedule 추가")
    if "register_calendar" in tools:
        tools.remove("register_calendar")
        fixes.append("캘린더 등록은 저장된 계획에 대해서만 별도 요청으로 처리")
    if intent == "PLAN" and "search_astro_guide" in tools:
        tools.remove("search_astro_guide")
        fixes.append("관측 계획 계산에는 지식 문서 검색이 필요 없어 제외")
    if "get_drive_time" in tools and not cond.get("origin"):
        tools.remove("get_drive_time")
        fixes.append("출발지가 없어 get_drive_time 제외")
    if "get_drive_time" in tools and intent == "PLAN" and not (cond.get("return_by") or cond.get("depart_after")):
        tools.remove("get_drive_time")
        fixes.append("시간 제약이 없어 이동 시간 계산 제외")
    tools.sort(key=lambda t: TOOL_ORDER.index(t) if t in TOOL_ORDER else len(TOOL_ORDER))
    return tools, fixes


def build_exec(cond: dict, exclude_ids: list[str]) -> tuple[dict, list[str]]:
    goal = cond.get("goal") or "stars"
    site_name, region, origin = cond.get("site_name"), cond.get("region"), cond.get("origin")
    criteria = []
    min_km = None
    if goal != "moon_ok" and origin and not site_name and not region:
        min_km = dark_min_km()
        criteria.append(f"빛 공해 정보는 API로 확인할 수 없어, 출발지에서 직선 {min_km}km 이상 떨어진 천문대를 우선 후보로 함")
    return {
        "round": 0,
        "moon_policy": "ignore" if goal == "moon_ok" else "avoid",
        "nights": cond.get("nights") or None,
        "nights_fixed": bool(cond.get("nights")),
        "nights_from_events": False,
        "query": site_name or (f"{region} 천문대" if region else "천문대"),
        "observatory_only": not site_name,
        "min_km": min_km,
        "max_km": cond.get("max_km"),
        "exclude_ids": list(exclude_ids),
        "site_size": 1 if site_name else MAX_SITES,
        "reuse_sites": False,
        "last_sites": [],
    }, criteria


def choose_tools_llm(state: dict, em, node: str) -> tuple[list[str], str, str]:
    """LLM 이 Tool 설명만 보고 고른다. 실패하면 규칙 계획. 치명적 실패는 LLMError 를 그대로 던진다."""
    intent, cond, message = state["intent"], state["conditions"], state["message"]
    tools_desc = "\n".join(f"- {s['function']['name']}: {s['function']['description']}" for s in registry.specs()
                           if s["function"]["name"] != "register_calendar")
    try:
        out = chat_json(PLAN_SYSTEM.format(tools=tools_desc), plan_user(intent, cond, message), em, node, "tool_selection")
        return [t for t in out.get("tools", []) if isinstance(t, str)], "llm", out.get("reason", "")
    except LLMError as e:
        if e.code in FATAL_CODES:
            raise
        return rule_plan(intent, cond, message), "rule", f"LLM 계획 실패({e.code}) → 규칙 계획 사용"


def missing_location(intent: str, cond: dict, final: list[str]) -> list[str]:
    if intent == "FACT" and COORD_TOOLS & set(final) and not any(cond.get(k) for k in ("origin", "site_name", "region")):
        return ["location"]
    return []


@traced("plan")
def plan(state: dict, config, em) -> dict:
    intent, cond = state["intent"], state["conditions"]
    try:
        chosen, source, reason = choose_tools_llm(state, em, "plan")
    except LLMError as e:
        return {"fatal": {"code": e.code, "message": e.message, "source": "LLM"}}

    final, fixes = validate_plan(intent, cond, chosen)
    em.emit("llm_decision", "plan", kind="plan", decision=chosen, reason=reason, source=source)
    if fixes:
        em.emit("plan_corrected", "plan", before=chosen, after=final, fixes=fixes)

    missing = missing_location(intent, cond, final)

    exclude = state["memory"].get("seen_site_ids", []) if state.get("exclude_previous_sites") else []
    ex, criteria = build_exec(cond, exclude)
    if intent == "FACT":
        ex["min_km"], criteria = None, []
    return {
        "plan": [{"tool": t, "purpose": TOOL_PURPOSE.get(t, "")} for t in final],
        "plan_source": source,
        "exec": {**ex, "criteria": criteria},
        "missing": missing,
    }


def route_after_plan(state: dict) -> str:
    return "respond" if state.get("fatal") or state.get("missing") else "execute"
