"""계획 관리 API (F3015, F3016)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..storage import plans
from ..storage.plans import PlanValidationError
from .schemas import Deleted, Plan, PlanCreate, PlanSaveResult, PlanUpdate

router = APIRouter(prefix="/plans", tags=["계획 관리"])


@router.get("", response_model=list[Plan], summary="계획 목록")
def list_plans(night_date: str | None = Query(None, pattern=r"^\d{4}-\d{2}-\d{2}$")) -> list[dict]:
    return plans.list_plans(night_date)


@router.post("", response_model=PlanSaveResult, status_code=201, summary="계획 저장 (겹치는 계획 함께 반환)")
def create_plan(body: PlanCreate) -> dict:
    try:
        plan, overlaps = plans.create(body.model_dump())
    except PlanValidationError as e:
        raise HTTPException(422, str(e))
    return {"plan": plan, "overlaps": overlaps}


@router.get("/{plan_id}", response_model=Plan, summary="계획 상세")
def get_plan(plan_id: int) -> dict:
    p = plans.get(plan_id)
    if not p:
        raise HTTPException(404, "계획을 찾을 수 없습니다")
    return p


@router.put("/{plan_id}", response_model=PlanSaveResult, summary="계획 수정 (겹치는 계획 함께 반환)")
def update_plan(plan_id: int, body: PlanUpdate) -> dict:
    try:
        res = plans.update(plan_id, body.model_dump(exclude_unset=True))
    except PlanValidationError as e:
        raise HTTPException(422, str(e))
    if res is None:
        raise HTTPException(404, "계획을 찾을 수 없습니다")
    plan, overlaps = res
    return {"plan": plan, "overlaps": overlaps}


@router.delete("/{plan_id}", response_model=Deleted, summary="계획 삭제")
def delete_plan(plan_id: int) -> dict:
    if not plans.delete(plan_id):
        raise HTTPException(404, "계획을 찾을 수 없습니다")
    return {"deleted": True}
