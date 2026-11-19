"""SQLite 연결과 스키마. 연산마다 새 연결을 열어 스레드 문제를 피한다."""
from __future__ import annotations

import os
import sqlite3
import threading
from contextlib import contextmanager
from pathlib import Path

from ..config import ROOT

SCHEMA = """
CREATE TABLE IF NOT EXISTS plans (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL,
    site_name     TEXT NOT NULL,
    site_address  TEXT,
    site_lat      REAL,
    site_lon      REAL,
    site_url      TEXT,
    night_date    TEXT NOT NULL,       -- 밤 날짜 YYYY-MM-DD (그날 저녁 ~ 다음날 새벽)
    observe_start TEXT NOT NULL,       -- YYYY-MM-DDTHH:MM
    observe_end   TEXT NOT NULL,
    depart_at     TEXT,                -- 출발지 출발 (선택)
    return_at     TEXT,                -- 출발지 귀가 (선택)
    goal          TEXT,
    status        TEXT,                -- 판정 (ok / partial / unknown_weather)
    basis_json    TEXT,                -- 판단 근거 (달, 구름, 이동 시간, 출처)
    memo          TEXT,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_plans_night ON plans(night_date);

CREATE TABLE IF NOT EXISTS sessions (
    session_id     TEXT PRIMARY KEY,
    title          TEXT,
    created_at     TEXT NOT NULL,
    last_active_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS runs (
    run_id        TEXT PRIMARY KEY,
    session_id    TEXT NOT NULL,
    user_message  TEXT,
    status        TEXT,
    replan_count  INTEGER DEFAULT 0,
    started_at    TEXT NOT NULL,
    ended_at      TEXT
);
CREATE INDEX IF NOT EXISTS idx_runs_session ON runs(session_id);

CREATE TABLE IF NOT EXISTS events (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    event_id     TEXT UNIQUE,
    session_id   TEXT NOT NULL,
    run_id       TEXT NOT NULL,
    seq          INTEGER NOT NULL,
    ts           TEXT NOT NULL,
    type         TEXT NOT NULL,
    node         TEXT,
    payload_json TEXT
);
CREATE INDEX IF NOT EXISTS idx_events_session ON events(session_id, run_id, seq);

-- 대화 (플래너 화면의 대화 목록). 실행 로그(sessions/runs/events, 로깅 Agent 소유)와 따로 둔다
CREATE TABLE IF NOT EXISTS conversations (
    session_id   TEXT PRIMARY KEY,
    title        TEXT,
    memory_json  TEXT,                 -- 대화 맥락 (조건·직전 후보·최근 대화) — 서버를 다시 켜도 이어서 대화
    created_at   TEXT NOT NULL,
    updated_at   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS conversation_turns (
    id           INTEGER PRIMARY KEY AUTOINCREMENT,
    session_id   TEXT NOT NULL,
    run_id       TEXT,
    user_message TEXT NOT NULL,
    result_json  TEXT,                 -- 화면을 다시 그릴 응답 (답변·후보 카드·조건). Tool 원본 응답은 넣지 않음
    created_at   TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_turns_session ON conversation_turns(session_id, id);
"""

_init_lock = threading.Lock()
_initialized: set[str] = set()


def db_path() -> Path:
    p = os.getenv("DB_PATH")
    return Path(p) if p else ROOT / "data" / "planner.db"


@contextmanager
def connect():
    path = db_path()
    key = str(path)
    if key not in _initialized:
        with _init_lock:
            if key not in _initialized:
                path.parent.mkdir(parents=True, exist_ok=True)
                with sqlite3.connect(path) as c:
                    c.executescript(SCHEMA)
                _initialized.add(key)
    conn = sqlite3.connect(path, timeout=10)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    try:
        yield conn
        conn.commit()
    finally:
        conn.close()
