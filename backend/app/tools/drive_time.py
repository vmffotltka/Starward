"""F3004 보조 정보 Tool — 카카오모빌리티 미래 운행 길찾기로 '그 시각 출발' 기준 이동 시간을 확보한다."""
from __future__ import annotations

from datetime import datetime, timedelta

from pydantic import BaseModel, Field

from ..config import now_kst
from ..domain import timeline as tl
from . import cache
from .base import CallStats, Tool, ToolError, ok
from .clients import kakao_get

URL = "https://apis-navi.kakaomobility.com/v1/future/directions"


class Args(BaseModel):
    from_lat: float = Field(..., ge=33.0, le=39.0, description="출발 위도")
    from_lon: float = Field(..., ge=124.0, le=132.0, description="출발 경도")
    to_lat: float = Field(..., ge=33.0, le=39.0, description="도착 위도")
    to_lon: float = Field(..., ge=124.0, le=132.0, description="도착 경도")
    depart_at: str | None = Field(None, description="출발 예정 시각 YYYY-MM-DDTHH:MM. 귀가편이면 철수 예정 시각. 생략하면 지금")


def run(a: Args, stats: CallStats) -> dict:
    now = now_kst()
    requested = a.depart_at
    note = None
    if requested:
        try:
            dep = tl.parse_dt(requested)
        except ValueError:
            raise ToolError("INVALID_INPUT", f"출발 시각 형식이 올바르지 않습니다: {requested} (YYYY-MM-DDTHH:MM)")
        if dep <= now:
            note = f"요청한 출발 시각({requested})이 이미 지나 지금 출발 기준으로 조회했습니다"
            dep = None
    else:
        dep = None
    if dep is None:
        dep = (now + timedelta(minutes=10)).replace(second=0, microsecond=0)
        if not note:
            note = "출발 시각을 지정하지 않아 지금 출발 기준으로 조회했습니다"

    params = {
        "origin": f"{a.from_lon:.6f},{a.from_lat:.6f}",
        "destination": f"{a.to_lon:.6f},{a.to_lat:.6f}",
        "departure_time": dep.strftime("%Y%m%d%H%M"),
        "summary": "true",
    }
    # 같은 구간·같은 시(hour) 출발은 같은 결과로 본다
    key = ("route", params["origin"], params["destination"], dep.strftime("%Y%m%d%H"))
    body = cache.get_or_fetch(key, lambda: kakao_get(URL, params), stats)

    routes = body.get("routes") or []
    if not routes or routes[0].get("result_code") != 0:
        code = routes[0].get("result_code") if routes else None
        raise ToolError("NO_ROUTE", f"자동차 경로를 찾지 못했습니다 (code={code})")
    s = routes[0]["summary"]
    duration = round(s["duration"] / 60)
    return ok(
        {"duration_min": duration, "distance_km": round(s["distance"] / 1000, 1),
         "depart_at": tl.fmt(dep), "arrive_at": tl.fmt(dep + timedelta(minutes=duration))},
        requested_depart_at=requested,
        estimated=note is not None and requested is not None,
        estimate_note=note,
    )


def route_path(from_lat: float, from_lon: float, to_lat: float, to_lon: float, max_points: int = 400) -> dict:
    """지도에 그릴 자동차 경로 (화면 표시용, Tool 아님). 지금 출발 기준 한 번 조회해 30분 캐시."""
    dep = (now_kst() + timedelta(minutes=10)).replace(second=0, microsecond=0)
    params = {"origin": f"{from_lon:.6f},{from_lat:.6f}", "destination": f"{to_lon:.6f},{to_lat:.6f}",
              "departure_time": dep.strftime("%Y%m%d%H%M"), "summary": "false"}
    key = ("route_path", params["origin"], params["destination"], dep.strftime("%Y%m%d%H"))
    body = cache.get_or_fetch(key, lambda: kakao_get(URL, params))
    routes = body.get("routes") or []
    if not routes or routes[0].get("result_code") != 0:
        raise ToolError("NO_ROUTE", "자동차 경로를 찾지 못했습니다")
    pts: list[list[float]] = []
    for sec in routes[0].get("sections", []):
        for road in sec.get("roads", []):
            v = road.get("vertexes", [])
            pts.extend([round(v[i + 1], 5), round(v[i], 5)] for i in range(0, len(v) - 1, 2))
    step = max(1, -(-len(pts) // max_points))      # 올림 나눗셈: 점 수를 max_points 이하로
    path = pts[::step] + ([pts[-1]] if pts and (len(pts) - 1) % step else [])
    s = routes[0]["summary"]
    return {"path": path, "duration_min": round(s["duration"] / 60), "distance_km": round(s["distance"] / 1000, 1),
            "source": "카카오모빌리티 길찾기 (지금 출발 기준 경로)"}


TOOL = Tool(
    name="get_drive_time",
    description=(
        "출발지와 관측지가 정해졌고 귀가 시각이나 출발 시각 제약이 있을 때, 그 시각에 출발하면 자동차로 얼마나 "
        "걸리는지 확인해야 하면 호출한다. 귀가편은 depart_at 에 철수 예정 시각을 넣는다."
    ),
    kind="external",
    args_model=Args,
    func=run,
    source="카카오모빌리티 미래 운행 정보 길찾기",
    requirement="F3004 (보조)",
    output_desc="duration_min, distance_km, depart_at, arrive_at; meta.estimated/estimate_note",
)
