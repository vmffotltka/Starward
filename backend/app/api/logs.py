"""실행 로그 API (F3014). 목록·상세·삭제만 제공한다 — 기록을 고칠 수 있으면 관찰의 의미가 사라지므로 수정 API 는 두지 않는다."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException

from ..storage import runlogs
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


@router.delete("/{session_id}", response_model=Deleted, summary="세션 실행 로그 삭제")
def delete_log(session_id: str) -> dict:
    if not runlogs.delete_session(session_id):
        raise HTTPException(404, "실행 로그를 찾을 수 없습니다")
    return {"deleted": True}
