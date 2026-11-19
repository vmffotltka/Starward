"""지도 화면용 API — 지도 키 전달, 경로 선, 장소 검색 (Agent 를 거치지 않는 조회)."""
from __future__ import annotations

from fastapi import APIRouter, HTTPException, Query

from ..config import env_str
from ..tools.base import ToolError
from ..tools.drive_time import route_path
from ..tools.sites import _search, _to_site

router = APIRouter(tags=["지도"])


def _http(e: ToolError) -> HTTPException:
    status = {"NO_RESULT": 404, "NO_ROUTE": 404, "NO_API_KEY": 503, "AUTH_ERROR": 503, "RATE_LIMIT": 429}.get(e.code, 502)
    return HTTPException(status_code=status, detail=e.message)


@router.get("/client-config", summary="화면 설정 (네이버 지도 Client ID — 브라우저에서 쓰는 공개 키, 도메인으로 제한됨)")
def client_config() -> dict:
    cid = env_str("NAVER_MAP_CLIENT_ID", "")
    return {"naver_map_client_id": cid or None, "naver_map_key_param": env_str("NAVER_MAP_KEY_PARAM", "ncpKeyId")}


@router.get("/route", summary="출발지 → 관측지 자동차 경로 선 (카카오모빌리티, 지금 출발 기준)")
def route(from_lat: float = Query(..., ge=33, le=39), from_lon: float = Query(..., ge=124, le=132),
          to_lat: float = Query(..., ge=33, le=39), to_lon: float = Query(..., ge=124, le=132)) -> dict:
    try:
        return route_path(from_lat, from_lon, to_lat, to_lon)
    except ToolError as e:
        raise _http(e)


@router.get("/observatories", summary="주변 천문대 찾기 (카카오 로컬 '천문대' 분류, 기준 위치에서 직선거리순)")
def observatories(lat: float = Query(37.5665, ge=33, le=39), lon: float = Query(126.978, ge=124, le=132),
                  q: str = Query("천문대", min_length=1, max_length=40), max_km: float = Query(300, gt=0, le=600)) -> dict:
    from ..tools.sites import haversine_km
    seen: dict[str, dict] = {}
    try:
        # 기준 위치 근처 정확도순 3페이지 + 전국 1페이지 (카카오는 검색어당 최대 45건)
        for page in (1, 2, 3):
            got = _search({"query": q, "size": 15, "page": page, "y": lat, "x": lon}, None)
            for d in got:
                seen.setdefault(str(d["id"]), d)
            if len(got) < 15:
                break
        for d in _search({"query": q, "size": 15}, None):
            seen.setdefault(str(d["id"]), d)
    except ToolError as e:
        raise _http(e)
    out = []
    for d in seen.values():
        s = _to_site(d)
        if q.endswith("천문대") and not (s["category"] or "").endswith("천문대"):
            continue            # 천문대 분류만 (식당 '천문대' 등 제외)
        s["distance_km"] = round(haversine_km(lat, lon, s["lat"], s["lon"]), 1)
        if s["distance_km"] <= max_km:
            out.append(s)
    out.sort(key=lambda s: s["distance_km"])
    return {"origin": {"lat": lat, "lon": lon}, "query": q, "sites": out,
            "source": "카카오 로컬 키워드 검색 (거리는 직선거리)"}


@router.get("/places", summary="장소 검색 (계획의 관측지를 지도에서 바꿀 때, 카카오 로컬)")
def places(q: str = Query(..., min_length=1, max_length=50)) -> list[dict]:
    try:
        docs = _search({"query": q, "size": 10}, None)
    except ToolError as e:
        raise _http(e)
    return [{k: s.get(k) for k in ("name", "address", "lat", "lon", "url", "category")} for s in map(_to_site, docs)]
