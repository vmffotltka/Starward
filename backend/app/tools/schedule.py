"""F3023 캘린더 연동 Tool (로컬 서버 API 툴): 일정 조회 · 계획 등록.

등록 Tool 은 계획 식별자만 입력으로 받는다. 제목·시각은 서버가 계획 저장소에서 읽어 모델이 값을 지어내지 못한다.
"""
from __future__ import annotations

from datetime import datetime

from pydantic import BaseModel, Field

from ..calendar_sync.providers import CalendarError, get_provider, night_window
from ..storage import plans
from .base import CallStats, Tool, ToolError, ok


class ScheduleArgs(BaseModel):
    date: str = Field(..., description="밤 날짜 YYYY-MM-DD (그날 17시 ~ 다음날 09시의 일정을 조회)")


class RegisterArgs(BaseModel):
    plan_id: int = Field(..., ge=1, description="저장된 관측 계획의 식별자")


def get_schedule(a: ScheduleArgs, stats: CallStats) -> dict:
    try:
        d = datetime.strptime(a.date, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError("INVALID_INPUT", f"날짜 형식이 올바르지 않습니다: {a.date}")
    start, end = night_window(d)
    provider = get_provider()
    try:
        events = provider.list_events(start, end)
    except CalendarError as e:
        raise ToolError(e.code, e.message)
    stats.api_calls += 1
    return ok({"date": a.date, "window": [start.strftime("%Y-%m-%dT%H:%M"), end.strftime("%Y-%m-%dT%H:%M")],
               "events": events}, provider=provider.name)


def register_calendar(a: RegisterArgs, stats: CallStats) -> dict:
    p = plans.get(a.plan_id)
    if not p:
        raise ToolError("NO_RESULT", f"#{a.plan_id} 계획을 찾을 수 없습니다")
    start = p.get("depart_at") or p["observe_start"]
    end = p.get("return_at") or p["observe_end"]
    desc = (f"관측 {p['observe_start'][11:16]}~{p['observe_end'][11:16]} · {p.get('site_address') or ''}\n"
            f"{p.get('site_url') or ''}\n천체 관측 플래너 계획 #{p['id']}")
    provider = get_provider()
    try:
        ev = provider.create_event(title=f"🔭 {p['title']}", start=start, end=end,
                                   location=p["site_name"], description=desc, plan_id=p["id"])
    except CalendarError as e:
        raise ToolError(e.code, e.message)
    stats.api_calls += 1
    return ok({"plan_id": p["id"], "event": ev}, provider=provider.name,
              note="이미 등록된 계획이라 기존 일정을 돌려줍니다" if ev.get("already_registered") else None)


SCHEDULE_TOOL = Tool(
    name="get_schedule",
    description="관측할 밤에 사용자의 다른 일정(약속·업무)이 있는지 확인해야 할 때, 또는 사용자가 그날 밤 일정을 물을 때 호출한다.",
    kind="local", args_model=ScheduleArgs, func=get_schedule,
    source="일정 저장소 (로컬 / Google Calendar)", requirement="F3023",
    output_desc="events[]: id, title, start, end, location, provider, link; window",
)

REGISTER_TOOL = Tool(
    name="register_calendar",
    description="사용자가 저장한 관측 계획을 캘린더에 등록해 달라고 할 때 호출한다. 계획 식별자(plan_id)만 받는다.",
    kind="local", args_model=RegisterArgs, func=register_calendar,
    source="일정 저장소 (로컬 / Google Calendar)", requirement="F3023",
    output_desc="plan_id, event{id, title, start, end, link}",
)
