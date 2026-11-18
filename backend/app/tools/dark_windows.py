"""F3002 후보 조회 Tool — 천문연 출몰시각으로 밤마다 '달 없는 어두운 시간' 후보를 만든다."""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Literal

from pydantic import BaseModel, Field

from ..config import now_kst
from ..domain import timeline as tl
from . import cache
from .base import CallStats, Tool, ToolError, ok
from .clients import data_go_kr_get

URL = "https://apis.data.go.kr/B090041/openapi/service/RiseSetInfoService/getLCRiseSetInfo"
DEFAULT_NIGHTS = 3
MAX_NIGHTS = 7


class Args(BaseModel):
    lat: float = Field(..., ge=33.0, le=39.0, description="관측 위치 위도 (관측지 검색 결과의 lat)")
    lon: float = Field(..., ge=124.0, le=132.0, description="관측 위치 경도 (관측지 검색 결과의 lon)")
    dates: list[str] | None = Field(
        None, description="밤 날짜 목록 YYYY-MM-DD. 각 날짜는 그날 저녁~다음날 새벽을 뜻함. 생략하면 오늘부터 3밤")
    moon_policy: Literal["avoid", "ignore"] = Field(
        "avoid", description="avoid: 달이 떠 있는 시간 제외(은하수·유성우·별 관측) / ignore: 달빛 무관(달·밝은 별)")


def _parse_date(s: str) -> date:
    try:
        return datetime.strptime(s, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError("INVALID_INPUT", f"날짜 형식이 올바르지 않습니다: {s} (YYYY-MM-DD)")


def _hhmm(day: date, v) -> datetime | None:
    s = str(v or "").strip()
    if len(s) >= 4 and s[:4].isdigit():
        h, m = int(s[:2]), int(s[2:4])
        if h < 24 and m < 60:
            return datetime(day.year, day.month, day.day, h, m)
    return None


def _riseset(lat: float, lon: float, d: date, stats: CallStats) -> dict:
    # 좌표를 0.1° 로 반올림해 호출 (수 km 차이는 출몰시각에 1분 미만 영향) -> 캐시 재사용률을 높임
    rlat, rlon = round(lat, 1), round(lon, 1)

    def fetch():
        items = data_go_kr_get(URL, {
            "locdate": d.strftime("%Y%m%d"), "latitude": rlat, "longitude": rlon, "dnYn": "Y", "_type": "json",
        })
        if not items:
            raise ToolError("NO_RESULT", f"{d} 출몰시각 결과가 없습니다")
        return items[0]

    return cache.get_or_fetch(("riseset", d.isoformat(), rlat, rlon), fetch, stats)


def compute_night(d: date, r0: dict, r1: dict, moon_policy: str) -> dict:
    """D 의 출몰시각(r0)과 D+1 의 출몰시각(r1)으로 밤 D 의 관측 가능 구간을 계산한다."""
    d1 = d + timedelta(days=1)
    dark_start = _hhmm(d, r0.get("aste"))      # 저녁 천문박명 종료
    dark_end = _hhmm(d1, r1.get("astm"))       # 다음날 아침 천문박명 시작
    if not dark_start or not dark_end:
        raise ToolError("NO_RESULT", f"{d} 천문박명 시각을 확인할 수 없습니다")

    events = []
    for day, r in ((d, r0), (d1, r1)):
        for field, kind in (("moonrise", "rise"), ("moonset", "set")):
            t = _hhmm(day, r.get(field))       # 빈 값 = 그날 해당 사건 없음 (오류 아님)
            if t:
                events.append((t, kind))

    dark = [(dark_start, dark_end)]
    moon_up = tl.moon_up_intervals(dark_start, dark_end, events)
    moon_unknown = moon_up is None
    if moon_policy == "ignore":
        windows = dark
    elif moon_unknown:
        windows = []                            # 달 위치를 모르면 임의로 '없음'으로 보지 않는다
    else:
        windows = tl.subtract(dark, moon_up)

    best = tl.longest(windows)
    return {
        "night_id": d.isoformat(),
        "date": d.isoformat(),
        "dark_start": tl.fmt(dark_start),
        "dark_end": tl.fmt(dark_end),
        "moon_up": tl.to_json(moon_up or []),
        "moon_state_unknown": moon_unknown,
        "windows": tl.to_json(windows),
        "window_minutes": tl.total_minutes(windows),
        "longest_minutes": tl.minutes(best) if best else 0,
        "sun_moon": {
            "sunset": tl.fmt(_hhmm(d, r0.get("sunset"))),
            "moonrise": tl.fmt(_hhmm(d, r0.get("moonrise"))),
            "moonset": tl.fmt(_hhmm(d, r0.get("moonset"))),
            "next_moonrise": tl.fmt(_hhmm(d1, r1.get("moonrise"))),
            "next_moonset": tl.fmt(_hhmm(d1, r1.get("moonset"))),
            "sunrise": tl.fmt(_hhmm(d1, r1.get("sunrise"))),
        },
    }


def run(a: Args, stats: CallStats) -> dict:
    defaulted = a.dates is None
    if defaulted:
        today = now_kst().date()
        nights = [today + timedelta(days=i) for i in range(DEFAULT_NIGHTS)]
    else:
        if not a.dates:
            raise ToolError("INVALID_INPUT", "밤 날짜가 비어 있습니다")
        nights = sorted({_parse_date(s) for s in a.dates})
        if len(nights) > MAX_NIGHTS:
            raise ToolError("INVALID_INPUT", f"한 번에 최대 {MAX_NIGHTS}밤까지 조회할 수 있습니다")

    results, failed, first_err = [], [], None
    for d in nights:
        try:
            r0 = _riseset(a.lat, a.lon, d, stats)
            r1 = _riseset(a.lat, a.lon, d + timedelta(days=1), stats)
            results.append(compute_night(d, r0, r1, a.moon_policy))
        except ToolError as e:
            if e.code in ("NO_API_KEY", "AUTH_ERROR", "RATE_LIMIT"):
                raise                                  # 다시 해도 같은 결과 -> 바로 실패
            failed.append({"date": d.isoformat(), "code": e.code, "message": e.message})
            first_err = first_err or e
    if not results:
        raise ToolError(first_err.code, first_err.message, failed=failed)

    return ok(
        {"lat": a.lat, "lon": a.lon, "moon_policy": a.moon_policy, "nights": results},
        requested_dates=a.dates,
        used_dates=[d.isoformat() for d in nights],
        defaulted=defaulted,
        default_note=f"날짜를 지정하지 않아 오늘부터 {DEFAULT_NIGHTS}밤을 조회했습니다" if defaulted else None,
        failed=failed,
    )


TOOL = Tool(
    name="get_dark_windows",
    description=(
        "관측할 밤 날짜(또는 범위)와 위치 좌표가 정해졌을 때, 각 밤에 하늘이 완전히 어둡고(천문박명 이후) "
        "달이 없는 시간대 후보를 구해야 하면 호출한다. 월출·월몰 시각을 물을 때도 쓴다. 날씨(구름)는 알려주지 않는다."
    ),
    kind="external",
    args_model=Args,
    func=run,
    source="한국천문연구원 출몰시각 정보 (공공데이터포털)",
    requirement="F3002",
    output_desc="nights[]: night_id, dark_start/end, moon_up[], windows[](달 없는 어두운 구간), window_minutes, longest_minutes, sun_moon{}",
)
