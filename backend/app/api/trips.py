"""일정 짜기 — 출발지 → (경유지) → 관측지 → (경유지) → 귀가지 시간표를 계산한다 (사용자가 화면에서 편집하는 기능).

- 가는 길: 관측 시작에 관측지에 도착하도록 뒤에서부터 거꾸로 계산 (구간마다 '그 시각 출발' 이동 시간, 경유지 머무는 시간 포함)
- 오는 길: 철수 시각에 관측지를 떠나 앞으로 계산
- 이동 시간은 get_drive_time(카카오모빌리티 미래 운행) Tool 을 그대로 쓰고, 지도에 그릴 경로 선은 따로 받는다
Agent 실행 흐름이 아니라 사용자가 정한 값을 계산하는 기능이라 LLM 은 쓰지 않는다.
"""
from __future__ import annotations

from datetime import timedelta
from typing import Literal

from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field, model_validator

from ..domain import timeline as tl
from ..tools import registry
from ..tools.base import ToolError
from ..tools.drive_time import route_path

router = APIRouter(prefix="/trip", tags=["일정 짜기"])
DT = r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}$"


class Stop(BaseModel):
    kind: Literal["start", "via", "site", "end"]
    name: str = Field(..., min_length=1, max_length=100)
    lat: float = Field(..., ge=33, le=39)
    lon: float = Field(..., ge=124, le=132)
    stay_min: int = Field(0, ge=0, le=600, description="경유지에서 머무는 시간(분)")
    address: str | None = None


class TripRequest(BaseModel):
    stops: list[Stop] = Field(..., min_length=2, max_length=8)
    observe: list[str] = Field(..., min_length=2, max_length=2, description="[관측 시작, 관측 끝]")
    leave_at: str | None = Field(None, pattern=DT, description="관측지에서 떠나는 시각 (없으면 관측 끝)")

    @model_validator(mode="after")
    def _shape(self):
        kinds = [s.kind for s in self.stops]
        if kinds.count("site") != 1:
            raise ValueError("관측지는 하나여야 합니다")
        if kinds[0] != "start" or kinds.count("start") != 1:
            raise ValueError("맨 앞은 출발지 하나여야 합니다")
        if "end" in kinds and (kinds[-1] != "end" or kinds.count("end") != 1):
            raise ValueError("귀가지는 맨 뒤 하나여야 합니다")
        return self


def _drive(a: Stop, b: Stop, depart) -> dict:
    r = registry.call("get_drive_time", {"from_lat": a.lat, "from_lon": a.lon, "to_lat": b.lat, "to_lon": b.lon,
                                         "depart_at": tl.fmt(depart)})
    if not r["ok"]:
        raise HTTPException(status_code=422, detail=f"{a.name} → {b.name}: {r['error']['message']}")
    return {"min": r["data"]["duration_min"], "km": r["data"]["distance_km"], "estimated": bool(r["meta"].get("estimated"))}


def _path(a: Stop, b: Stop) -> list | None:
    try:
        return route_path(a.lat, a.lon, b.lat, b.lon, max_points=250)["path"]
    except ToolError:
        return None


@router.post("", summary="일정 시간표 계산 (출발지 → 경유지 → 관측지 → 경유지 → 귀가지)")
def plan_trip(req: TripRequest) -> dict:
    stops = req.stops
    si = next(i for i, s in enumerate(stops) if s.kind == "site")
    obs_s, obs_e = tl.parse_dt(req.observe[0]), tl.parse_dt(req.observe[1])
    leave = tl.parse_dt(req.leave_at) if req.leave_at else obs_e
    times: list[dict] = [{} for _ in stops]
    legs: list[dict] = []
    estimated = False

    # 가는 길: 관측지 도착 = 관측 시작, 뒤에서부터
    t = obs_s
    times[si]["arrive"] = obs_s
    for i in range(si, 0, -1):
        a, b = stops[i - 1], stops[i]
        first = _drive(a, b, t - timedelta(minutes=90))           # 대략 출발 시각으로 한 번
        d = _drive(a, b, t - timedelta(minutes=first["min"]))     # 그 시각 출발로 다시
        dep = t - timedelta(minutes=d["min"])
        estimated |= d["estimated"]
        legs.insert(0, {"from": i - 1, "to": i, "depart_at": tl.fmt(dep), "arrive_at": tl.fmt(t), "duration_min": d["min"],
                        "distance_km": d["km"], "path": _path(a, b)})
        times[i - 1]["depart"] = dep
        t = dep - timedelta(minutes=a.stay_min if a.kind == "via" else 0)
        if a.kind == "via":
            times[i - 1]["arrive"] = t

    # 오는 길: 철수 시각에 출발, 앞으로
    t = leave
    times[si]["depart"] = leave
    for i in range(si, len(stops) - 1):
        a, b = stops[i], stops[i + 1]
        d = _drive(a, b, t)
        arr = t + timedelta(minutes=d["min"])
        estimated |= d["estimated"]
        legs.append({"from": i, "to": i + 1, "depart_at": tl.fmt(t), "arrive_at": tl.fmt(arr), "duration_min": d["min"],
                     "distance_km": d["km"], "path": _path(a, b)})
        times[i + 1]["arrive"] = arr
        t = arr + timedelta(minutes=b.stay_min if b.kind == "via" else 0)
        if b.kind == "via":
            times[i + 1]["depart"] = t

    out_stops = [{**s.model_dump(), "arrive_at": tl.fmt(times[i]["arrive"]) if times[i].get("arrive") else None,
                  "depart_at": tl.fmt(times[i]["depart"]) if times[i].get("depart") else None} for i, s in enumerate(stops)]
    return {
        "stops": out_stops, "legs": legs, "observe": req.observe, "leave_at": tl.fmt(leave),
        "depart_at": out_stops[0]["depart_at"], "return_at": out_stops[-1]["arrive_at"] if stops[-1].kind == "end" else None,
        "drive_min": sum(l["duration_min"] for l in legs), "distance_km": round(sum(l["distance_km"] for l in legs), 1),
        "estimated": estimated,
        "note": "지난 시각 출발 구간은 지금 출발 기준 이동 시간으로 계산했어요" if estimated else None,
        "source": "카카오모빌리티 미래 운행 정보 길찾기 (구간별 그 시각 출발 기준)",
    }
