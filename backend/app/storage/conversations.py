"""플래너 대화 저장 — 대화 목록·다시 보기·이어서 대화하기.

실행 로그(로깅 Agent 가 저장, 수정 불가)와는 목적이 달라 따로 저장한다.
- conversations: 세션별 제목과 대화 맥락(memory) — 서버를 다시 켜도 "1번 저장해줘" 같은 후속 요청이 이어진다
- conversation_turns: 요청 1건마다 사용자 문장과 화면을 다시 그릴 응답 요약
"""
from __future__ import annotations

import json
import os

from ..config import now_kst
from .db import connect


def enabled() -> bool:
    """검증 스크립트처럼 화면 대화 목록에 남길 필요가 없는 실행은 SAVE_CONVERSATIONS=off 로 끈다."""
    return os.getenv("SAVE_CONVERSATIONS", "on").lower() not in ("off", "0", "false")

# 화면을 다시 그리는 데 필요한 응답 필드만 (trace 등 실행 기록은 실행 로그에 있다)
RESULT_KEYS = ("run_id", "intent", "status", "reply", "conditions", "candidates", "replan_count", "errors",
               "sky_targets", "saved_plan", "metrics")


def _now() -> str:
    return now_kst().strftime("%Y-%m-%dT%H:%M:%S")


def save_turn(session_id: str, message: str, result: dict, memory: dict) -> None:
    if not enabled():
        return
    now = _now()
    data = {k: result.get(k) for k in RESULT_KEYS}
    if data.get("metrics"):
        data["metrics"] = {k: v for k, v in data["metrics"].items() if k != "llm_calls_by_node"}
    with connect() as c:
        c.execute(
            "INSERT INTO conversations (session_id, title, memory_json, created_at, updated_at) VALUES (?,?,?,?,?) "
            "ON CONFLICT(session_id) DO UPDATE SET memory_json=excluded.memory_json, updated_at=excluded.updated_at",
            (session_id, message[:60], json.dumps(memory, ensure_ascii=False, default=str), now, now))
        c.execute("INSERT INTO conversation_turns (session_id, run_id, user_message, result_json, created_at) VALUES (?,?,?,?,?)",
                  (session_id, result.get("run_id"), message, json.dumps(data, ensure_ascii=False, default=str), now))


def load_memory(session_id: str) -> dict | None:
    with connect() as c:
        row = c.execute("SELECT memory_json FROM conversations WHERE session_id=?", (session_id,)).fetchone()
    return json.loads(row["memory_json"]) if row and row["memory_json"] else None


def list_all(limit: int = 50) -> list[dict]:
    with connect() as c:
        rows = c.execute(
            "SELECT c.session_id, c.title, c.created_at, c.updated_at, COUNT(t.id) AS turns, "
            "(SELECT user_message FROM conversation_turns WHERE session_id=c.session_id ORDER BY id DESC LIMIT 1) AS last_message "
            "FROM conversations c LEFT JOIN conversation_turns t ON t.session_id=c.session_id "
            "GROUP BY c.session_id ORDER BY c.updated_at DESC LIMIT ?", (limit,)).fetchall()
    return [dict(r) for r in rows]


def get(session_id: str) -> dict | None:
    with connect() as c:
        conv = c.execute("SELECT session_id, title, created_at, updated_at FROM conversations WHERE session_id=?",
                         (session_id,)).fetchone()
        if not conv:
            return None
        turns = c.execute("SELECT run_id, user_message, result_json, created_at FROM conversation_turns "
                          "WHERE session_id=? ORDER BY id", (session_id,)).fetchall()
    return {**dict(conv), "turns": [{"run_id": t["run_id"], "user_message": t["user_message"], "created_at": t["created_at"],
                                     "result": json.loads(t["result_json"] or "{}")} for t in turns]}


def delete_all() -> list[str]:
    with connect() as c:
        ids = [r["session_id"] for r in c.execute("SELECT session_id FROM conversations").fetchall()]
        c.execute("DELETE FROM conversation_turns")
        c.execute("DELETE FROM conversations")
    return ids


def delete(session_id: str) -> bool:
    with connect() as c:
        c.execute("DELETE FROM conversation_turns WHERE session_id=?", (session_id,))
        n = c.execute("DELETE FROM conversations WHERE session_id=?", (session_id,)).rowcount
    return n > 0
