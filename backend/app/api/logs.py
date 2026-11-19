"""실행 로그 API (F3014). 목록·상세·삭제만 제공한다 — 기록을 고칠 수 있으면 관찰의 의미가 사라지므로 수정 API 는 두지 않는다."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..storage import evaluations, runlogs
from .schemas import Deleted, SessionLog, SessionSummary

router = APIRouter(prefix="/logs", tags=["실행 로그"])


@router.get("", response_model=list[SessionSummary], summary="세션별 실행 로그 목록")
def list_logs() -> list[dict]:
    return runlogs.list_sessions()


@router.get("/{session_id}", response_model=SessionLog, summary="세션 실행 로그 상세 (요청 → 이벤트, 실행 순서)")
def get_log(session_id: str) -> dict:
    s = runlogs.get_session(session_id)
    if not s:
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return s


@router.get("/runs/{run_id}/evaluation", summary="실행 1건에 대한 로깅 Agent 판정·진단 (F3020)")
def get_evaluation(run_id: str) -> dict:
    ev = evaluations.get(run_id)
    if not ev:
        raise HTTPException(404, "아직 판정이 없습니다")
    return ev


@router.post("/runs/{run_id}/evaluate", summary="실행 1건 다시 판정 (규칙 판정 + 이상일 때만 LLM 진단)")
def evaluate(run_id: str) -> dict:
    from ..logging_agent.agent import logging_agent

    events = runlogs.get_run_events(run_id)
    if not events:
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return logging_agent.evaluate_run(run_id, events[0]["session_id"])


@router.delete("", summary="실행 로그 전체 삭제 (수정은 여전히 불가)")
def delete_all_logs() -> dict:
    return {"deleted": runlogs.delete_all()}


@router.delete("/{session_id}", response_model=Deleted, summary="세션 실행 로그 삭제")
def delete_log(session_id: str) -> dict:
    if not runlogs.delete_session(session_id):
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return {"deleted": True}
