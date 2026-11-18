"""일정 API (F3023). 조회·추가·삭제는 현재 구현체(로컬/Google)를 그대로 쓰고, 등록은 Tool 을 거친다."""
from __future__ import annotations

from datetime import datetime, timedelta

from fastapi import APIRouter, HTTPException, Query
from pydantic import BaseModel, Field

from ..calendar_sync.providers import CalendarError, get_provider
from ..tools import registry
from .schemas import DT, Deleted

router = APIRouter(tags=["일정 (캘린더)"])


class ScheduleIn(BaseModel):
    title: str = Field(..., min_length=1, max_length=100)
    start: str = Field(..., pattern=DT)
    end: str = Field(..., pattern=DT)
    location: str | None = None


@router.get("/schedule", summary="일정 목록 (기간)")
def list_schedule(start: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"), days: int = Query(14, ge=1, le=60)) -> dict:
    s = datetime.strptime(start, "%Y-%m-%d")
    p = get_provider()
    try:
        events = p.list_events(s, s + timedelta(days=days))
    except CalendarError as e:
        raise HTTPException(400, e.message)
    return {"provider": p.name, "events": events}


@router.post("/schedule", status_code=201, summary="일정 추가")
def add_schedule(body: ScheduleIn) -> dict:
    if body.end <= body.start:
        raise HTTPException(422, "종료 시각이 시작 시각보다 빠릅니다")
    p = get_provider()
    try:
        return p.create_event(body.title, body.start, body.end, location=body.location or "")
    except CalendarError as e:
        raise HTTPException(400, e.message)


@router.delete("/schedule/{event_id}", response_model=Deleted, summary="일정 삭제")
def delete_schedule(event_id: str) -> dict:
    try:
        ok = get_provider().delete_event(event_id)
    except Exception:  # noqa: BLE001
        raise HTTPException(400, "일정을 삭제하지 못했어요")
    if not ok:
        raise HTTPException(404, "일정을 찾을 수 없습니다")
    return {"deleted": True}


@router.post("/plans/{plan_id}/calendar", summary="저장한 계획을 캘린더에 등록 (register_calendar Tool, plan_id 만 전달)")
def register(plan_id: int) -> dict:
    res = registry.call("register_calendar", {"plan_id": plan_id})
    if not res["ok"]:
        code = 404 if res["error"]["code"] == "NO_RESULT" else 400
        raise HTTPException(code, res["error"]["message"])
    return {**res["data"], "provider": res["meta"].get("provider"), "note": res["meta"].get("note")}
