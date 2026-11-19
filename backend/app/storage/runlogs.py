"""실행 로그 저장소 (F3013, F3014). 세션 단위로 저장하고, 목록·상세·삭제만 제공한다 (수정 없음)."""
from __future__ import annotations

import json

from .db import connect


def append_event(ev: dict) -> None:
    """이벤트 1건을 발생 순서대로 덧붙인다. run_start/run_end 는 runs 테이블도 갱신한다."""
    p = ev.get("payload") or {}
    with connect() as c:
        c.execute(
            """INSERT INTO sessions (session_id, title, created_at, last_active_at) VALUES (?, ?, ?, ?)
               ON CONFLICT(session_id) DO UPDATE SET last_active_at = excluded.last_active_at""",
            (ev["session_id"], (p.get("message") or "")[:60] if ev["type"] == "run_start" else None, ev["ts"], ev["ts"]),
        )
        if ev["type"] == "run_start":
            c.execute("UPDATE sessions SET title = COALESCE(title, ?) WHERE session_id = ?",
                      ((p.get("message") or "")[:60], ev["session_id"]))
            c.execute("INSERT OR IGNORE INTO runs (run_id, session_id, user_message, status, started_at) VALUES (?,?,?,?,?)",
                      (ev["run_id"], ev["session_id"], p.get("message"), "running", ev["ts"]))
        elif ev["type"] == "run_end":
            c.execute("UPDATE runs SET status = ?, replan_count = ?, ended_at = ? WHERE run_id = ?",
                      (p.get("status"), p.get("replan_count", 0), ev["ts"], ev["run_id"]))
        c.execute(
            "INSERT OR IGNORE INTO events (event_id, session_id, run_id, seq, ts, type, node, payload_json) VALUES (?,?,?,?,?,?,?,?)",
            (ev["event_id"], ev["session_id"], ev["run_id"], ev["seq"], ev["ts"], ev["type"], ev.get("node"),
             json.dumps(p, ensure_ascii=False, default=str)),
        )


def list_sessions() -> list[dict]:
    with connect() as c:
        rows = c.execute(
            """SELECT s.session_id, s.title, s.created_at, s.last_active_at,
                      COUNT(DISTINCT r.run_id) AS run_count,
                      COALESCE(SUM(r.replan_count), 0) AS replan_total,
                      (SELECT COUNT(*) FROM events e WHERE e.session_id = s.session_id) AS event_count
               FROM sessions s LEFT JOIN runs r ON r.session_id = s.session_id
               GROUP BY s.session_id ORDER BY s.last_active_at DESC"""
        ).fetchall()
    return [dict(r) for r in rows]


def get_session(session_id: str) -> dict | None:
    with connect() as c:
        s = c.execute("SELECT * FROM sessions WHERE session_id = ?", (session_id,)).fetchone()
        if not s:
            return None
        runs = [dict(r) for r in c.execute("SELECT * FROM runs WHERE session_id = ? ORDER BY started_at", (session_id,))]
        evs = c.execute("SELECT * FROM events WHERE session_id = ? ORDER BY ts, seq", (session_id,)).fetchall()
    by_run: dict[str, list] = {r["run_id"]: [] for r in runs}
    for e in evs:
        d = dict(e)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        by_run.setdefault(d["run_id"], []).append(d)
    from . import evaluations
    evals = evaluations.for_session(session_id)
    for r in runs:
        r["events"] = sorted(by_run.get(r["run_id"], []), key=lambda x: x["seq"])
        r["evaluation"] = evals.get(r["run_id"])
    return {**dict(s), "runs": runs}


def get_run_events(run_id: str) -> list[dict]:
    with connect() as c:
        evs = c.execute("SELECT * FROM events WHERE run_id = ? ORDER BY seq", (run_id,)).fetchall()
    out = []
    for e in evs:
        d = dict(e)
        d["payload"] = json.loads(d.pop("payload_json") or "{}")
        out.append(d)
    return out


def delete_all() -> int:
    ids = [s["session_id"] for s in list_sessions()]
    for sid in ids:
        delete_session(sid)
    return len(ids)


def delete_session(session_id: str) -> bool:
    from . import evaluations
    evaluations.delete_session(session_id)
    with connect() as c:
        c.execute("DELETE FROM events WHERE session_id = ?", (session_id,))
        c.execute("DELETE FROM runs WHERE session_id = ?", (session_id,))
        cur = c.execute("DELETE FROM sessions WHERE session_id = ?", (session_id,))
    return cur.rowcount > 0
