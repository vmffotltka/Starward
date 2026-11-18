"""일정 저장소 구현체 (F3023). 로컬(SQLite) 과 Google Calendar 가 같은 입출력 형식을 따른다.

일정 형식: {"id", "title", "start": "YYYY-MM-DDTHH:MM", "end", "location", "provider", "link", "plan_id"}
CALENDAR_PROVIDER=local (기본) | google
"""
from __future__ import annotations

import os
from datetime import datetime, timedelta
from pathlib import Path

from ..config import ROOT, env_str, now_kst
from ..domain import timeline as tl
from ..storage.db import connect

SCHEMA = """
CREATE TABLE IF NOT EXISTS schedules (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    title       TEXT NOT NULL,
    start_at    TEXT NOT NULL,
    end_at      TEXT NOT NULL,
    location    TEXT,
    description TEXT,
    plan_id     INTEGER,
    created_at  TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_schedules_start ON schedules(start_at);
"""


class CalendarError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


class LocalCalendar:
    name = "local"

    def _conn(self):
        return connect()

    def list_events(self, start: datetime, end: datetime) -> list[dict]:
        with connect() as c:
            c.executescript(SCHEMA)
            rows = c.execute("SELECT * FROM schedules WHERE start_at < ? AND end_at > ? ORDER BY start_at",
                             (tl.fmt(end), tl.fmt(start))).fetchall()
        return [self._out(dict(r)) for r in rows]

    def create_event(self, title: str, start: str, end: str, location: str = "", description: str = "",
                     plan_id: int | None = None) -> dict:
        with connect() as c:
            c.executescript(SCHEMA)
            if plan_id is not None:
                dup = c.execute("SELECT * FROM schedules WHERE plan_id = ?", (plan_id,)).fetchone()
                if dup:
                    return {**self._out(dict(dup)), "already_registered": True}
            cur = c.execute(
                "INSERT INTO schedules (title, start_at, end_at, location, description, plan_id, created_at) VALUES (?,?,?,?,?,?,?)",
                (title, start, end, location, description, plan_id, now_kst().isoformat(timespec="seconds")))
            row = c.execute("SELECT * FROM schedules WHERE id = ?", (cur.lastrowid,)).fetchone()
        return self._out(dict(row))

    def delete_event(self, event_id: str) -> bool:
        with connect() as c:
            c.executescript(SCHEMA)
            cur = c.execute("DELETE FROM schedules WHERE id = ?", (int(event_id),))
        return cur.rowcount > 0

    @staticmethod
    def _out(r: dict) -> dict:
        return {"id": str(r["id"]), "title": r["title"], "start": r["start_at"], "end": r["end_at"],
                "location": r.get("location"), "provider": "local", "link": None, "plan_id": r.get("plan_id")}


class GoogleCalendar:
    """Google Calendar API 구현체. 최초 1회 scripts/google_auth.py 로 계정을 연결해 token 을 만든다."""
    name = "google"
    SCOPES = ["https://www.googleapis.com/auth/calendar.events"]

    def __init__(self, service=None):
        self._service = service           # 테스트에서 가짜 서비스를 넣을 수 있다

    @staticmethod
    def token_path() -> Path:
        return Path(os.getenv("GOOGLE_TOKEN") or ROOT / "data" / "google_token.json")

    def service(self):
        if self._service is not None:
            return self._service
        tp = self.token_path()
        if not tp.exists():
            raise CalendarError("NO_CALENDAR_AUTH", "Google 계정이 연결되지 않았습니다 (scripts/google_auth.py 실행 필요)")
        from google.auth.transport.requests import Request
        from google.oauth2.credentials import Credentials
        from googleapiclient.discovery import build

        creds = Credentials.from_authorized_user_file(str(tp), self.SCOPES)
        if not creds.valid:
            if creds.expired and creds.refresh_token:
                creds.refresh(Request())
                tp.write_text(creds.to_json(), encoding="utf-8")
            else:
                raise CalendarError("NO_CALENDAR_AUTH", "Google 인증이 만료되었습니다 (scripts/google_auth.py 다시 실행)")
        self._service = build("calendar", "v3", credentials=creds, cache_discovery=False)
        return self._service

    @staticmethod
    def _iso(s: str) -> str:
        return s + ":00+09:00"

    @staticmethod
    def _parse(v: dict) -> str:
        if "dateTime" in v:
            return v["dateTime"][:16]
        return v["date"] + "T00:00"           # 종일 일정

    def _out(self, e: dict) -> dict:
        return {"id": e["id"], "title": e.get("summary", "(제목 없음)"), "start": self._parse(e["start"]),
                "end": self._parse(e["end"]), "location": e.get("location"), "provider": "google",
                "link": e.get("htmlLink"), "plan_id": (e.get("extendedProperties", {}).get("private", {}) or {}).get("plan_id")}

    def list_events(self, start: datetime, end: datetime) -> list[dict]:
        try:
            items = self.service().events().list(
                calendarId=env_str("GOOGLE_CALENDAR_ID", "primary"), timeMin=self._iso(tl.fmt(start)),
                timeMax=self._iso(tl.fmt(end)), singleEvents=True, orderBy="startTime").execute().get("items", [])
        except CalendarError:
            raise
        except Exception as e:  # noqa: BLE001
            raise CalendarError("API_ERROR", f"Google Calendar 조회 실패 ({type(e).__name__})")
        return [self._out(e) for e in items]

    def create_event(self, title: str, start: str, end: str, location: str = "", description: str = "",
                     plan_id: int | None = None) -> dict:
        body = {"summary": title, "location": location, "description": description,
                "start": {"dateTime": self._iso(start), "timeZone": "Asia/Seoul"},
                "end": {"dateTime": self._iso(end), "timeZone": "Asia/Seoul"},
                "extendedProperties": {"private": {"plan_id": str(plan_id) if plan_id is not None else ""}}}
        try:
            e = self.service().events().insert(calendarId=env_str("GOOGLE_CALENDAR_ID", "primary"), body=body).execute()
        except CalendarError:
            raise
        except Exception as ex:  # noqa: BLE001
            raise CalendarError("API_ERROR", f"Google Calendar 등록 실패 ({type(ex).__name__})")
        return self._out(e)

    def delete_event(self, event_id: str) -> bool:
        self.service().events().delete(calendarId=env_str("GOOGLE_CALENDAR_ID", "primary"), eventId=event_id).execute()
        return True


_override = None


def get_provider():
    if _override is not None:
        return _override
    return GoogleCalendar() if env_str("CALENDAR_PROVIDER", "local") == "google" else LocalCalendar()


def set_provider(p) -> None:
    """테스트용: 구현체 교체."""
    global _override
    _override = p


def enabled() -> bool:
    return env_str("CALENDAR_PROVIDER", "local") != "off"


def night_window(d) -> tuple[datetime, datetime]:
    """밤 D 의 일정 확인 구간: D 17:00 ~ D+1 09:00"""
    start = datetime(d.year, d.month, d.day, 17)
    return start, start + timedelta(hours=16)
