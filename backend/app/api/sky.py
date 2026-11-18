"""메인 화면용 '오늘 밤 하늘' — 등록된 Tool 을 그대로 호출해 실제 값만 돌려준다 (Agent 를 거치지 않는 조회)."""
from __future__ import annotations

from fastapi import APIRouter, Query

from ..config import now_kst
from ..tools import registry

router = APIRouter(tags=["오늘 밤 하늘"])


@router.get("/sky/tonight", summary="오늘 밤 어두운 시간·달·시간별 하늘 (천문연 출몰시각 + 기상청 단기예보)")
def tonight(lat: float = Query(37.5665, ge=33, le=39), lon: float = Query(126.978, ge=124, le=132),
            name: str = Query("서울", max_length=30)) -> dict:
    today = now_kst().date().isoformat()
    dark = registry.call("get_dark_windows", {"lat": lat, "lon": lon, "dates": [today]})
    fc = registry.call("get_sky_forecast", {"lat": lat, "lon": lon, "date": today})
    night = dark["data"]["nights"][0] if dark["ok"] else None
    return {
        "place": name, "date": today, "night": night,
        "hours": [[h["at"], h["state"]] for h in fc["data"]["hours"]] if fc["ok"] else [],
        "errors": [r["error"]["message"] for r in (dark, fc) if not r["ok"]],
        "sources": ["한국천문연구원 출몰시각", "기상청 단기예보"],
    }
