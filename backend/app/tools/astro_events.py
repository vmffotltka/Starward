"""F3002 보충 Tool — 천문연 천문현상 정보로 유성우 등 이벤트가 있는 밤을 후보에 더한다."""
from __future__ import annotations

from pydantic import BaseModel, Field

from ..config import now_kst
from . import cache
from .base import CallStats, Tool, ToolError, ok
from .clients import data_go_kr_get

URL = "https://apis.data.go.kr/B090041/openapi/service/AstroEventInfoService/getAstroEventInfo"


class Args(BaseModel):
    year: int | None = Field(None, ge=2000, le=2100, description="연도. 생략하면 올해")
    month: int | None = Field(None, ge=1, le=12, description="월. 생략하면 이번 달")
    keyword: str | None = Field(None, description="현상 이름으로 거르기 (예: '유성우', '쌍둥이자리')")


def _fetch(year: int, month: int, stats: CallStats) -> list[dict]:
    def fetch():
        return data_go_kr_get(URL, {"solYear": str(year), "solMonth": f"{month:02d}", "_type": "json"})
    return cache.get_or_fetch(("events", year, month), fetch, stats, ttl=24 * 3600)


def run(a: Args, stats: CallStats) -> dict:
    now = now_kst()
    year, month = a.year or now.year, a.month or now.month
    items = _fetch(year, month, stats)

    notes, events = [], []
    for it in items:
        raw_date = str(it.get("locdate", "")).strip()
        if len(raw_date) == 6:                       # 월간 설명 항목 ("202612")
            notes.append({"title": (it.get("astroTitle") or "").strip(),
                          "text": " ".join(str(it.get("astroEvent") or "").split())})
        elif len(raw_date) == 8 and raw_date.isdigit():
            events.append({
                "date": f"{raw_date[:4]}-{raw_date[4:6]}-{raw_date[6:]}",
                "time": (it.get("astroTime") or "").strip() or None,
                "name": " ".join(str(it.get("astroEvent") or "").split()),
            })

    if a.keyword:
        kw = a.keyword.strip()
        events = [e for e in events if kw in e["name"]]
        notes = [n for n in notes if kw in n["title"] or kw in n["text"]]
    if not events and not notes:
        raise ToolError("NO_RESULT", f"{year}년 {month}월에 해당하는 천문현상이 없습니다"
                        + (f" (검색어: {a.keyword})" if a.keyword else ""))

    return ok({"year": year, "month": month, "notes": notes, "events": events},
              defaulted=a.year is None or a.month is None)


TOOL = Tool(
    name="get_astro_events",
    description=(
        "사용자가 유성우·행성 근접·합삭 같은 천문 현상을 보고 싶어 하거나 '이번 달 볼 만한 현상'을 물을 때, "
        "또는 날짜를 정하지 않아 현상이 있는 밤을 후보에 넣어야 할 때 호출한다."
    ),
    kind="external",
    args_model=Args,
    func=run,
    source="한국천문연구원 천문현상 정보 (공공데이터포털)",
    requirement="F3002 (보충)",
    output_desc="notes[](월간 설명), events[]: date, time, name",
)
