"""F3003 상세정보 Tool — 기상청 단기예보로 밤 시간대의 구름·강수를 확보한다."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from pydantic import BaseModel, Field

from ..config import now_kst
from ..domain import timeline as tl
from . import cache
from .base import CallStats, Tool, ToolError, ok
from .clients import data_go_kr_get
from .kma_grid import latlon_to_grid

URL = "https://apis.data.go.kr/1360000/VilageFcstInfoService_2.0/getVilageFcst"
BASE_HOURS = (2, 5, 8, 11, 14, 17, 20, 23)
NIGHT_FROM_HOUR = 18        # 밤 D = D 18:00 ~ D+1 07:00
NIGHT_TO_HOUR = 7
NIGHT_HOURS = 24 - NIGHT_FROM_HOUR + NIGHT_TO_HOUR

SKY_TEXT = {"1": "맑음", "3": "구름많음", "4": "흐림"}
PTY_TEXT = {"0": "없음", "1": "비", "2": "비/눈", "3": "눈", "4": "소나기"}


class Args(BaseModel):
    lat: float = Field(..., ge=33.0, le=39.0, description="관측지 위도")
    lon: float = Field(..., ge=124.0, le=132.0, description="관측지 경도")
    date: str = Field(..., description="밤 날짜 YYYY-MM-DD (그날 18시 ~ 다음날 07시를 조회)")


def base_times(now: datetime) -> list[tuple[str, str]]:
    """가장 최근 발표 시각부터 2개 (발표 후 약 10분 뒤 조회 가능). 최신분이 비면 직전분 사용."""
    t = now - timedelta(minutes=10)
    out = []
    for _ in range(2):
        hours = [h for h in BASE_HOURS if h <= t.hour]
        if hours:
            out.append((t.strftime("%Y%m%d"), f"{hours[-1]:02d}00"))
            t = t.replace(hour=hours[-1], minute=0) - timedelta(minutes=1)
        else:
            prev = t - timedelta(days=1)
            out.append((prev.strftime("%Y%m%d"), "2300"))
            t = prev.replace(hour=23, minute=0) - timedelta(minutes=1)
    return out


def state_of(sky: str | None, pty: str | None) -> str:
    if pty and pty != "0":
        return "rain"
    return {"1": "clear", "3": "partly", "4": "cloudy"}.get(sky or "", "unknown")


def _fetch(nx: int, ny: int, stats: CallStats) -> tuple[list[dict], str]:
    for base_date, base_time in base_times(now_kst()):
        def fetch(bd=base_date, bt=base_time):
            return data_go_kr_get(URL, {
                "pageNo": 1, "numOfRows": 2000, "dataType": "JSON",
                "base_date": bd, "base_time": bt, "nx": nx, "ny": ny,
            })
        rows = cache.get_or_fetch(("kma", nx, ny, base_date, base_time), fetch, stats)
        if rows:
            return rows, f"{base_date} {base_time}"
    raise ToolError("NO_RESULT", "단기예보 발표 자료가 아직 없습니다")


def run(a: Args, stats: CallStats) -> dict:
    try:
        d: date = datetime.strptime(a.date, "%Y-%m-%d").date()
    except ValueError:
        raise ToolError("INVALID_INPUT", f"날짜 형식이 올바르지 않습니다: {a.date} (YYYY-MM-DD)")

    nx, ny = latlon_to_grid(a.lat, a.lon)
    rows, base = _fetch(nx, ny, stats)

    by_time: dict[datetime, dict] = {}
    for r in rows:
        cat = r.get("category")
        if cat in ("SKY", "PTY", "POP"):
            at = datetime.strptime(f'{r["fcstDate"]}{r["fcstTime"]}', "%Y%m%d%H%M")
            by_time.setdefault(at, {})[cat] = str(r["fcstValue"])
    all_times = sorted(by_time)
    fc_range = [tl.fmt(all_times[0]), tl.fmt(all_times[-1])] if all_times else None

    start = datetime(d.year, d.month, d.day, NIGHT_FROM_HOUR)
    end = start + timedelta(hours=NIGHT_HOURS)
    hours = [t for t in all_times if start <= t < end]
    if not hours:
        raise ToolError("NO_FORECAST",
                        f"{d} 밤은 단기예보 범위({fc_range[0][:10]} ~ {fc_range[1][:10]}) 밖이라 날씨를 확인할 수 없습니다"
                        if fc_range else f"{d} 밤 예보가 없습니다",
                        forecast_range=fc_range, base=base)

    out = []
    for t in hours:
        v = by_time[t]
        out.append({
            "at": tl.fmt(t),
            "sky": v.get("SKY"), "pty": v.get("PTY"), "pop": int(v["POP"]) if v.get("POP", "").isdigit() else None,
            "state": state_of(v.get("SKY"), v.get("PTY")),
            "text": f'{SKY_TEXT.get(v.get("SKY"), "?")}, 강수 {PTY_TEXT.get(v.get("PTY"), "?")}',
        })
    partial = len(hours) < NIGHT_HOURS
    covered = [tl.fmt(hours[0]), tl.fmt(hours[-1] + timedelta(hours=1))]
    return ok(
        {"date": d.isoformat(), "grid": [nx, ny], "hours": out, "covered": covered},
        base=base,
        forecast_range=fc_range,
        requested=[tl.fmt(start), tl.fmt(end)],
        partial=partial,
        estimated=partial,
        estimate_note=(f"요청한 밤 시간대 중 {covered[0]} ~ {covered[1]} 만 예보가 있습니다. 나머지 시간은 날씨를 판단하지 않습니다"
                       if partial else None),
    )


TOOL = Tool(
    name="get_sky_forecast",
    description=(
        "후보 밤과 관측지 좌표가 정해진 뒤, 그 밤 시간대(18시~다음날 07시)에 구름·비 때문에 관측이 막히는지 "
        "판단해야 할 때 호출한다. 오늘부터 약 4일 뒤까지만 예보가 있으며, 그 밖이면 NO_FORECAST 를 돌려준다."
    ),
    kind="external",
    args_model=Args,
    func=run,
    source="기상청 단기예보 조회서비스 (공공데이터포털)",
    requirement="F3003",
    output_desc="hours[]: at, sky(1맑음/3구름많음/4흐림), pty, pop, state(clear/partly/cloudy/rain); covered; meta.partial/estimated",
)
