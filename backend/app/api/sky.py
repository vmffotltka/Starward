"""메인 화면용 '오늘 밤 하늘' — 등록된 Tool 을 그대로 호출해 실제 값만 돌려준다 (Agent 를 거치지 않는 조회)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..config import now_kst
from ..domain import timeline as tl
from ..tools import registry
from ..tools.sky_targets import bodies_at
from ..tools.base import ToolError
from ..tools.sites import reverse_region

router = APIRouter(tags=["오늘 밤 하늘"])


@router.get("/sky/tonight", summary="오늘 밤 어두운 시간·달·시간별 하늘·볼거리 (천문연 출몰시각 + 기상청 단기예보 + 천체 위치 계산)")
def tonight(lat: float = Query(37.5665, ge=33, le=39), lon: float = Query(126.978, ge=124, le=132),
            name: str = Query("서울", max_length=30)) -> dict:
    today = now_kst().date().isoformat()
    dark = registry.call("get_dark_windows", {"lat": lat, "lon": lon, "dates": [today]})
    fc = registry.call("get_sky_forecast", {"lat": lat, "lon": lon, "date": today})
    night = dark["data"]["nights"][0] if dark["ok"] else None
    targets, moon = [], None
    if night and night.get("dark_start") and night.get("dark_end"):
        tg = registry.call("get_sky_targets", {"lat": lat, "lon": lon, "start": night["dark_start"],
                                               "end": night["dark_end"], "limit": 9})
        if tg["ok"]:
            targets, moon = tg["data"]["targets"], tg["data"]["moon"]
    # 하늘 지도: 어두운 시간 가운데 시각의 행성·달 위치 (별은 화면이 별 목록으로 직접 계산)
    bodies = []
    if night and night.get("dark_start") and night.get("dark_end"):
        s, e = tl.parse_dt(night["dark_start"]), tl.parse_dt(night["dark_end"])
        bodies = bodies_at(lat, lon, s + (e - s) / 2)
    return {
        "place": name, "lat": lat, "lon": lon, "date": today, "night": night,
        "hours": [[h["at"], h["state"]] for h in fc["data"]["hours"]] if fc["ok"] else [],
        "targets": targets, "moon": moon, "bodies": bodies,
        "errors": [r["error"]["message"] for r in (dark, fc) if not r["ok"]],
        "sources": ["한국천문연구원 출몰시각", "기상청 단기예보", "천체 위치 계산(PyEphem)"],
    }


@router.get("/geo/region", summary="좌표 -> 지역 이름 (브라우저 '내 위치'를 출발지로 쓸 때, 카카오 로컬)")
def region(lat: float = Query(..., ge=33, le=39), lon: float = Query(..., ge=124, le=132)) -> dict:
    try:
        return reverse_region(lat, lon)
    except ToolError as e:
        raise HTTPException(status_code=404 if e.code == "NO_RESULT" else 502, detail=e.message)
