"""백엔드 API 요청·응답 형식 (F3017)."""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel, Field

DT = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$"
DATE = r"^\d{4}-\d{2}-\d{2}$"


# ---------------------------------------------------------------- 대화
class ChatRequest(BaseModel):
    session_id: str | None = Field(None, max_length=64, description="이어서 대화할 세션. 없으면 새 세션")
    message: str = Field(..., min_length=1, max_length=1000)


class ChatResponse(BaseModel):
    session_id: str
    run_id: str
    intent: str | None = Field(None, description="PLAN | FACT | SAVE | CHAT")
    status: str | None = Field(None, description="answered | partial | asked | limit_reached | exhausted | saved | chat | error")
    reply: str | None
    conditions: dict[str, Any] = Field(default_factory=dict, description="기준·선호·제약 조건")
    plan: list[dict[str, Any]] = Field(default_factory=list, description="Tool 호출 계획")
    candidates: list[dict[str, Any]] = Field(default_factory=list, description="판단한 후보 (추천 번호 no 포함)")
    replan_count: int = 0
    replan_history: list[dict[str, Any]] = Field(default_factory=list)
    saved_plan: dict[str, Any] | None = None
    overlaps: list[dict[str, Any]] = Field(default_factory=list)
    errors: list[dict[str, Any]] = Field(default_factory=list, description="Tool 실패 (코드·사유)")
    agent_mode: str | None = Field(None, description="single | planner_worker")
    task_list: list[dict[str, Any]] = Field(default_factory=list, description="Planner 작업 목록 (planner_worker 모드)")
    suggestions: list[str] = Field(default_factory=list, description="이어서 보낼 만한 후속 요청 (규칙으로 생성)")
    sky_targets: list[dict[str, Any]] = Field(default_factory=list, description="사실 조회에서 계산한 관측지·밤별 볼거리")
    metrics: dict[str, Any] = Field(default_factory=dict)
    trace: list[dict[str, Any]] = Field(default_factory=list, description="실행 이벤트 (실행 순서)")


# ---------------------------------------------------------------- 계획
class PlanBase(BaseModel):
    title: str | None = Field(None, max_length=100)
    site_name: str | None = Field(None, max_length=100)
    site_address: str | None = None
    site_lat: float | None = None
    site_lon: float | None = None
    site_url: str | None = None
    night_date: str | None = Field(None, pattern=DATE, description="밤 날짜 (그날 저녁 ~ 다음날 새벽)")
    observe_start: str | None = Field(None, pattern=DT)
    observe_end: str | None = Field(None, pattern=DT)
    depart_at: str | None = Field(None, pattern=DT)
    return_at: str | None = Field(None, pattern=DT)
    goal: str | None = None
    status: str | None = None
    basis: dict[str, Any] | None = None
    memo: str | None = Field(None, max_length=500)


class PlanCreate(PlanBase):
    site_name: str = Field(..., max_length=100)
    night_date: str = Field(..., pattern=DATE)
    observe_start: str = Field(..., pattern=DT)
    observe_end: str = Field(..., pattern=DT)


class PlanUpdate(PlanBase):
    pass


class Plan(PlanBase):
    id: int
    created_at: str
    updated_at: str


class Overlap(BaseModel):
    id: int
    title: str
    span: list[str]


class PlanSaveResult(BaseModel):
    plan: Plan
    overlaps: list[Overlap] = Field(default_factory=list, description="같은 밤에 시간이 겹치는 기존 계획")


# ---------------------------------------------------------------- 실행 로그
class Event(BaseModel):
    event_id: str
    session_id: str
    run_id: str
    seq: int
    ts: str
    type: str
    node: str | None = None
    payload: dict[str, Any] = Field(default_factory=dict)


class Run(BaseModel):
    run_id: str
    session_id: str
    user_message: str | None = None
    status: str | None = None
    replan_count: int = 0
    started_at: str
    ended_at: str | None = None
    events: list[Event] = Field(default_factory=list)
    evaluation: dict[str, Any] | None = Field(None, description="로깅 Agent 판정(규칙)과 진단(LLM, 이상일 때만)")


class SessionSummary(BaseModel):
    session_id: str
    title: str | None = None
    created_at: str
    last_active_at: str
    run_count: int = 0
    replan_total: int = 0
    event_count: int = 0


class SessionLog(BaseModel):
    session_id: str
    title: str | None = None
    created_at: str
    last_active_at: str
    runs: list[Run] = Field(default_factory=list)


# ---------------------------------------------------------------- 상태
class Health(BaseModel):
    ok: bool
    keys: dict[str, bool] = Field(description="API 키 설정 여부 (값은 노출하지 않음)")
    missing_keys: list[str]
    model: str
    agent_mode: str
    logging_agent: dict[str, Any]


class Deleted(BaseModel):
    deleted: bool
