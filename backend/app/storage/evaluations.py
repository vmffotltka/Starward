"""로깅 Agent 판정 저장소 (F3020). 판정과 진단을 따로 저장한다."""
from __future__ import annotations

import json

from ..config import now_kst
from .db import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS evaluations (
    run_id         TEXT PRIMARY KEY,
    session_id     TEXT NOT NULL,
    verdict        TEXT NOT NULL,          -- 정상 / 이상 / 판정 불가 (규칙)
    warning_count  INTEGER DEFAULT 0,
    result_json    TEXT,                   -- 규칙별 판정 상세
    diagnosis_json TEXT,                   -- LLM 진단 (경고가 있을 때만, 판정과 분리)
    created_at     TEXT NOT NULL,
    diagnosed_at   TEXT
);
CREATE INDEX IF NOT EXISTS idx_eval_session ON evaluations(session_id, created_at);
"""


def _ensure(c) -> None:
    c.executescript(SCHEMA)


def save_verdict(run_id: str, session_id: str, result: dict) -> None:
    with connect() as c:
        _ensure(c)
        c.execute(
            """INSERT INTO evaluations (run_id, session_id, verdict, warning_count, result_json, created_at)
               VALUES (?,?,?,?,?,?)
               ON CONFLICT(run_id) DO UPDATE SET verdict=excluded.verdict, warning_count=excluded.warning_count,
               result_json=excluded.result_json""",
            (run_id, session_id, result["verdict"], result.get("warning_count", 0),
             json.dumps(result, ensure_ascii=False, default=str), now_kst().isoformat(timespec="seconds")),
        )


def save_diagnosis(run_id: str, diagnosis: dict) -> None:
    with connect() as c:
        _ensure(c)
        c.execute("UPDATE evaluations SET diagnosis_json = ?, diagnosed_at = ? WHERE run_id = ?",
                  (json.dumps(diagnosis, ensure_ascii=False), now_kst().isoformat(timespec="seconds"), run_id))


def _row(r) -> dict:
    d = dict(r)
    d["result"] = json.loads(d.pop("result_json") or "{}")
    d["diagnosis"] = json.loads(d.pop("diagnosis_json") or "null")
    return d


def get(run_id: str) -> dict | None:
    with connect() as c:
        _ensure(c)
        r = c.execute("SELECT * FROM evaluations WHERE run_id = ?", (run_id,)).fetchone()
    return _row(r) if r else None


def latest_for_session(session_id: str) -> dict | None:
    """메인 Agent 가 참조하는 형식: 같은 세션의 가장 최근 판정."""
    with connect() as c:
        _ensure(c)
        r = c.execute("SELECT * FROM evaluations WHERE session_id = ? ORDER BY created_at DESC LIMIT 1",
                      (session_id,)).fetchone()
    return _row(r) if r else None


def for_session(session_id: str) -> dict[str, dict]:
    with connect() as c:
        _ensure(c)
        rows = c.execute("SELECT * FROM evaluations WHERE session_id = ?", (session_id,)).fetchall()
    return {r["run_id"]: _row(r) for r in rows}


def delete_session(session_id: str) -> None:
    with connect() as c:
        _ensure(c)
        c.execute("DELETE FROM evaluations WHERE session_id = ?", (session_id,))
