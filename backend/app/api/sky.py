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


KIND_RANK = {"planet": 0, "deep_sky": 1, "constellation": 2, "star": 3, "moon": 4}
HOW_RANK = {"맨눈": 0, "쌍안경": 1, "망원경": 2}
_UPCOMING: dict = {}          # (위치, 날짜, 일수) -> (만든 시각, 결과)  — 30분 동안 재사용


@router.get("/sky/upcoming", summary="오늘부터 며칠 밤 동안 볼 수 있는 천체 (밤별 가장 높이 뜨는 시각·방향, 달 밝기) — 볼거리 가이드")
def upcoming(lat: float = Query(37.5665, ge=33, le=39), lon: float = Query(126.978, ge=124, le=132),
             name: str = Query("서울", max_length=30), days: int = Query(10, ge=1, le=14)) -> dict:
    import time as _t
    from datetime import timedelta
    today = now_kst().date()
    ck = (round(lat, 2), round(lon, 2), today.isoformat(), days)
    hit = _UPCOMING.get(ck)
    if hit and _t.time() - hit[0] < 1800:
        return {**hit[1], "place": name}
    dates = [(today + timedelta(days=i)).isoformat() for i in range(days)]
    all_nights = []
    for i in range(0, len(dates), 7):                 # 출몰시각 Tool 은 한 번에 7밤까지
        dark = registry.call("get_dark_windows", {"lat": lat, "lon": lon, "dates": dates[i:i + 7]})
        if not dark["ok"]:
            if all_nights:
                break                                  # 뒤쪽 밤만 실패하면 앞쪽 결과로
            raise HTTPException(status_code=502, detail=dark["error"]["message"])
        all_nights += dark["data"]["nights"]
    nights, objects = [], {}
    for n in all_nights:
        if not (n.get("dark_start") and n.get("dark_end")):
            continue
        tg = registry.call("get_sky_targets", {"lat": lat, "lon": lon, "start": n["dark_start"], "end": n["dark_end"], "limit": 20})
        s, e = tl.parse_dt(n["dark_start"]), tl.parse_dt(n["dark_end"])
        moon = tg["data"]["moon"] if tg["ok"] else None
        nights.append({"date": n["date"], "dark": [n["dark_start"], n["dark_end"]], "moonless": n["windows"],
                       "moon_up": n["moon_up"], "moon": moon, "bodies": bodies_at(lat, lon, s + (e - s) / 2)})
        for t in (tg["data"]["targets"] if tg["ok"] else []):
            k = f"star:{t['star']}" if t["kind"] == "star" else t["key"]
            o = objects.setdefault(k, {"id": k, **{f: t.get(f) for f in ("key", "star", "ra", "dec", "name", "kind", "how", "note",
                                                                              "constellation")}, "nights": []})
            o["nights"].append({"date": n["date"], **{f: t[f] for f in ("best_at", "alt", "dir", "visible")}})
    ordered = sorted(objects.values(), key=lambda o: (o["nights"][0]["date"], KIND_RANK.get(o["kind"], 9), HOW_RANK.get(o["how"], 3),
                                                      -max(x["alt"] for x in o["nights"])))
    out = {"place": name, "lat": lat, "lon": lon, "nights": nights, "objects": ordered,
           "sources": ["한국천문연구원 출몰시각", "천체 위치 계산(PyEphem)"]}
    _UPCOMING[ck] = (_t.time(), out)
    return out


@router.get("/sky/sim", summary="하늘 시뮬레이터 자료 — 그 장소·그 밤의 해·달·행성 위치(30분 간격), 박명, 시간별 구름 예보")
def sim(lat: float = Query(..., ge=33, le=39), lon: float = Query(..., ge=124, le=132),
        date: str = Query(..., pattern=r"^\d{4}-\d{2}-\d{2}$"), name: str = Query("관측지", max_length=60)) -> dict:
    from datetime import timedelta
    from ..tools.sky_targets import sky_track
    dark = registry.call("get_dark_windows", {"lat": lat, "lon": lon, "dates": [date]})
    if not dark["ok"]:
        raise HTTPException(status_code=502, detail=dark["error"]["message"])
    n = dark["data"]["nights"][0]
    sm = n.get("sun_moon") or {}
    # 해 지기 30분 전 ~ 다음날 해 뜨고 30분 뒤 (시각이 없으면 17시 ~ 다음날 7시)
    nxt = (tl.parse_dt(f"{date}T12:00") + timedelta(days=1)).date().isoformat()
    s = tl.parse_dt(sm["sunset"]) if sm.get("sunset") else tl.parse_dt(f"{date}T17:00")
    e = tl.parse_dt(sm["sunrise"]) if sm.get("sunrise") else tl.parse_dt(f"{nxt}T07:00")     # sunrise = 다음날 아침
    start, end = s - timedelta(minutes=30), e + timedelta(minutes=30)
    fc = registry.call("get_sky_forecast", {"lat": lat, "lon": lon, "date": date})
    return {
        "place": name, "lat": lat, "lon": lon, "date": date, "start": tl.fmt(start), "end": tl.fmt(end),
        "dark": [n.get("dark_start"), n.get("dark_end")], "moon_up": n.get("moon_up"), "sun_moon": sm,
        "hours": [[h["at"], h["state"], h.get("text")] for h in fc["data"]["hours"]] if fc["ok"] else [],
        "forecast_note": None if fc["ok"] else fc["error"]["message"],
        "track": sky_track(lat, lon, start, end, 30),
        "sources": ["한국천문연구원 출몰시각", "기상청 단기예보", "천체 위치 계산(PyEphem)", "별·은하수: d3-celestial"],
    }


@router.get("/sky/events", summary="이번 달·다음 달 천문현상 (유성우 극대·행성 근접·삭망 등, 한국천문연구원 천문현상)")
def events(months: int = Query(2, ge=1, le=3)) -> dict:
    now = now_kst()
    out, notes, errors = [], [], []
    y, m = now.year, now.month
    for _ in range(months):
        r = registry.call("get_astro_events", {"year": y, "month": m})
        if r["ok"]:
            out += [e for e in r["data"]["events"] if e["date"] >= now.date().isoformat()]
            notes += r["data"].get("notes") or []
        else:
            errors.append(r["error"]["message"])
        y, m = (y + 1, 1) if m == 12 else (y, m + 1)
    return {"events": out, "notes": notes, "errors": errors, "source": "한국천문연구원 천문현상 정보"}


@router.get("/geo/region", summary="좌표 -> 지역 이름 (브라우저 '내 위치'를 출발지로 쓸 때, 카카오 로컬)")
def region(lat: float = Query(..., ge=33, le=39), lon: float = Query(..., ge=124, le=132)) -> dict:
    try:
        return reverse_region(lat, lon)
    except ToolError as e:
        raise HTTPException(status_code=404 if e.code == "NO_RESULT" else 502, detail=e.message)
