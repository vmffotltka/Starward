"""대화 맥락 (F3010).

보관: 병합된 조건, 직전 후보 요약(번호 포함), 이미 본 관측지 id, 최근 대화 6턴, 마지막 저장 계획 id
보관하지 않음: Tool 원본 응답, API 키, 오류 상세
"""
from __future__ import annotations

import copy
import threading

MAX_TURNS = 6

_store: dict[str, dict] = {}
_lock = threading.Lock()


def empty() -> dict:
    return {"conditions": {}, "last_candidates": [], "seen_site_ids": [], "history": [], "last_plan_id": None}


def load(session_id: str) -> dict:
    with _lock:
        mem = _store.get(session_id)
    if mem is None:
        # 서버를 다시 켠 뒤 예전 대화를 이어 갈 때: 저장해 둔 대화 맥락을 불러온다
        try:
            from ..storage import conversations
            mem = conversations.load_memory(session_id)
        except Exception:  # noqa: BLE001 - 저장소 문제로 대화가 막히지 않게
            mem = None
        if mem is not None:
            with _lock:
                _store[session_id] = mem
    return copy.deepcopy({**empty(), **mem} if mem else empty())


def save(session_id: str, mem: dict) -> None:
    mem = copy.deepcopy(mem)
    mem["history"] = mem.get("history", [])[-MAX_TURNS * 2:]
    with _lock:
        _store[session_id] = mem


def drop(session_id: str) -> None:
    with _lock:
        _store.pop(session_id, None)


def summarize_candidate(no: int, c: dict) -> dict:
    """후보를 맥락용 요약으로 줄인다 (저장 요청 '1번 저장해줘' 처리에 필요한 값만)."""
    return {
        "no": no,
        "candidate_id": c["candidate_id"],
        "status": c["status"],
        "site": {k: c["site"].get(k) for k in ("site_id", "name", "address", "lat", "lon", "url", "distance_km")},
        "night": c["night"],
        "observe": c["observe"],
        "observe_minutes": c["observe_minutes"],
        "goal": c.get("goal"),
        "travel": c.get("travel", {}),
        "leave_by": c.get("leave_by"),
        "weather_summary": (c.get("weather") or {}).get("summary"),
        "weather_hours": (c.get("weather") or {}).get("hours"),
        "moon_up": c.get("moon_up"),
        "dark": c.get("dark"),
        "targets": c.get("targets"),
        "origin": c.get("origin"),
    }
