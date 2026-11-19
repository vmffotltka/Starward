"""플래너 대화 목록 API — 이전 대화 다시 보기·이어서 대화하기·삭제."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..agent import memory
from ..storage import conversations

router = APIRouter(prefix="/conversations", tags=["대화 목록"])


@router.get("", summary="대화 목록 (최근 순)")
def list_conversations(limit: int = Query(50, ge=1, le=200)) -> list[dict]:
    return conversations.list_all(limit)


@router.delete("", summary="대화 전체 삭제 (대화 맥락 포함. 저장한 계획·실행 로그는 그대로)")
def delete_all_conversations() -> dict:
    ids = conversations.delete_all()
    for sid in ids:
        memory.drop(sid)
    return {"deleted": len(ids)}


@router.get("/{session_id}", summary="대화 다시 보기 (요청과 응답 요약)")
def get_conversation(session_id: str) -> dict:
    conv = conversations.get(session_id)
    if not conv:
        raise HTTPException(status_code=404, detail="대화를 찾을 수 없습니다")
    return conv


@router.delete("/{session_id}", summary="대화 삭제 (대화 맥락도 함께 지움. 실행 로그는 실행 기록 화면에서 따로 삭제)")
def delete_conversation(session_id: str) -> dict:
    if not conversations.delete(session_id):
        raise HTTPException(status_code=404, detail="대화를 찾을 수 없습니다")
    memory.drop(session_id)
    return {"deleted": session_id}
