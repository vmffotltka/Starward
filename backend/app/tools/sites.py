"""F3004 보조 정보 Tool — 카카오 로컬로 관측지 이름·주소·좌표·링크를 찾는다."""
from __future__ import annotations

import math

from pydantic import BaseModel, Field

from . import cache
from .base import CallStats, Tool, ToolError, ok
from .clients import kakao_get

URL = "https://dapi.kakao.com/v2/local/search/keyword.json"
ADDR_URL = "https://dapi.kakao.com/v2/local/search/address.json"


class Args(BaseModel):
    query: str = Field("천문대", min_length=1, max_length=50,
                       description="검색어. 관측지를 정하지 않았으면 '천문대', 특정 장소면 그 이름 (예: '별마로천문대')")
    origin_lat: float | None = Field(None, ge=33.0, le=39.0, description="출발지 위도. 주면 가까운 순으로 정렬")
    origin_lon: float | None = Field(None, ge=124.0, le=132.0, description="출발지 경도")
    min_km: float | None = Field(None, ge=0, le=400,
                                 description="출발지로부터 최소 직선거리(km). 도심 불빛을 피해야 하는 관측(은하수·유성우)이면 지정")
    max_km: float | None = Field(None, gt=0, le=400, description="출발지로부터 최대 직선거리(km)")
    observatory_only: bool = Field(True, description="카카오 분류가 '천문대'인 곳만. 천문대가 아닌 특정 장소를 찾을 때는 false")
    exclude_ids: list[str] = Field(default_factory=list, description="이미 본 관측지 site_id (재계획 시 제외)")
    size: int = Field(5, ge=1, le=10, description="돌려줄 관측지 수")


def _search(params: dict, stats: CallStats | None) -> list[dict]:
    key = ("kakao_kw", tuple(sorted(params.items())))
    return cache.get_or_fetch(key, lambda: kakao_get(URL, params).get("documents", []), stats)


def haversine_km(lat1: float, lon1: float, lat2: float, lon2: float) -> float:
    r = 6371.0
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp, dl = p2 - p1, math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * r * math.asin(math.sqrt(h))


def _to_site(d: dict) -> dict:
    dist = d.get("distance")
    return {
        "site_id": str(d.get("id")),
        "name": d.get("place_name"),
        "address": d.get("road_address_name") or d.get("address_name"),
        "lat": float(d["y"]),
        "lon": float(d["x"]),
        "url": d.get("place_url"),
        "category": d.get("category_name"),
        "distance_km": round(int(dist) / 1000, 1) if dist else None,
    }


def run(a: Args, stats: CallStats) -> dict:
    has_origin = a.origin_lat is not None and a.origin_lon is not None
    # 카카오는 최대 45건만 주고, 좌표를 주면 출발지 근처만 나온다.
    # -> (1) 좌표 없이 전국 정확도순 1페이지  (2) 좌표 기준 정확도순 1~3페이지 를 합치고 거리는 직접 계산한다.
    docs: dict[str, dict] = {}
    for d in _search({"query": a.query, "size": 15}, stats):
        docs.setdefault(str(d["id"]), d)
    if has_origin:
        for page in (1, 2, 3):
            got = _search({"query": a.query, "size": 15, "page": page, "y": a.origin_lat, "x": a.origin_lon}, stats)
            for d in got:
                docs.setdefault(str(d["id"]), d)
            if len(got) < 15:
                break

    sites = []
    for d in docs.values():
        s = _to_site(d)
        if a.observatory_only and not (s["category"] or "").endswith("천문대"):
            continue
        if has_origin:
            s["distance_km"] = round(haversine_km(a.origin_lat, a.origin_lon, s["lat"], s["lon"]), 1)
        sites.append(s)

    excluded = set(a.exclude_ids)
    sites = [s for s in sites if s["site_id"] not in excluded]
    if has_origin:
        if a.min_km:
            sites = [s for s in sites if s["distance_km"] >= a.min_km]
        if a.max_km:
            sites = [s for s in sites if s["distance_km"] <= a.max_km]
        sites.sort(key=lambda s: s["distance_km"])
    if not sites:
        cond = []
        if has_origin and (a.min_km or a.max_km):
            cond.append(f"{a.min_km or 0:g}~{a.max_km or '∞'}km")
        if a.observatory_only:
            cond.append("천문대 분류만")
        if excluded:
            cond.append(f"이미 본 {len(excluded)}곳 제외")
        raise ToolError("NO_RESULT", f"'{a.query}' 검색 결과가 없습니다" + (f" ({', '.join(cond)})" if cond else ""))
    return ok({"query": a.query, "sites": sites[: a.size]},
              sorted_by_distance=has_origin, candidates_considered=len(docs),
              distance_note="거리는 출발지 기준 직선거리이며, 실제 이동 시간은 get_drive_time 으로 확인" if has_origin else None)


def resolve_place(query: str) -> dict:
    """출발지 이름 -> 좌표. 사용자가 이미 말한 값을 좌표로 바꾸는 일이라 Tool 이 아니라 실행 흐름에서 직접 호출.

    실패하면 ToolError 를 그대로 던진다.
    """
    # 1) 지역명이면 주소 검색 (마지막 지역명이 입력과 정확히 맞을 때만: '양평' -> '양평동1가' 같은 오인 방지)
    q = query.strip()
    key = ("kakao_addr", q)
    addr = cache.get_or_fetch(key, lambda: kakao_get(ADDR_URL, {"query": q, "size": 1}).get("documents", []))
    if addr:
        last = addr[0]["address_name"].split()[-1]
        whole = addr[0]["address_name"].replace(" ", "")
        if last == q or (last[:-1] == q and last[-1] in "시군구도동읍면") \
                or (" " in q and whole.endswith(q.replace(" ", ""))):     # '강남구 역삼동' 처럼 상위 지역을 함께 말한 경우
            return {"name": addr[0]["address_name"], "address": addr[0]["address_name"],
                    "lat": float(addr[0]["y"]), "lon": float(addr[0]["x"])}
    # 2) 아니면 장소 키워드 검색 첫 결과 (역·건물 등)
    docs = _search({"query": q, "size": 15}, None)
    if not docs:
        raise ToolError("NO_RESULT", f"출발지 '{query}' 위치를 찾지 못했습니다")
    s = _to_site(docs[0])
    return {"name": s["name"], "address": s["address"], "lat": s["lat"], "lon": s["lon"]}


REGION_URL = "https://dapi.kakao.com/v2/local/geo/coord2regioncode.json"


def reverse_region(lat: float, lon: float) -> dict:
    """좌표 -> 지역 이름 (브라우저 '내 위치'를 출발지 문장으로 바꿀 때). 법정동 기준 '구 동' 형태를 돌려준다."""
    key = ("kakao_region", round(lat, 3), round(lon, 3))
    docs = cache.get_or_fetch(key, lambda: kakao_get(REGION_URL, {"x": lon, "y": lat}).get("documents", []))
    doc = next((d for d in docs if d.get("region_type") == "B"), docs[0] if docs else None)
    if not doc:
        raise ToolError("NO_RESULT", "이 위치의 지역 이름을 찾지 못했습니다")
    parts = [doc.get("region_2depth_name"), doc.get("region_3depth_name")]
    short = " ".join(p for p in parts if p) or doc.get("region_1depth_name")
    return {"name": short, "full": doc.get("address_name"), "lat": lat, "lon": lon}


TOOL = Tool(
    name="search_observation_sites",
    description=(
        "관측 장소를 정하지 않았을 때 출발지 근처의 천문대·관측지 후보를 찾거나, 사용자가 말한 특정 장소의 "
        "위치(좌표)·주소·링크가 필요할 때 호출한다. 결과의 lat/lon 은 다른 Tool 의 입력으로 쓴다."
    ),
    kind="external",
    args_model=Args,
    func=run,
    source="카카오 로컬 키워드 검색",
    requirement="F3004",
    output_desc="sites[]: site_id, name, address, lat, lon, url, category, distance_km",
)
