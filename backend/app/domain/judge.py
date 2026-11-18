"""제약 적합성 판단 (F3008). LLM 을 쓰지 않는 계산식.

관측 가능 = 달 없는 어두운 시간 ∩ [도착 가능, 철수 시한] ∩ 하늘 상태
판정: ok(충족) > partial(부분 충족: 구름많음 포함) > unknown_weather(예보 없음) > fail(불충족)
"""
from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Any

from . import timeline as tl

STATUS_LABEL = {"ok": "충족", "partial": "부분 충족", "unknown_weather": "날씨 미확인", "fail": "불충족"}
STATUS_RANK = {"ok": 0, "partial": 1, "unknown_weather": 2, "fail": 3}
STATE_LABEL = {"clear": "맑음", "partly": "구름많음", "cloudy": "흐림", "rain": "비/눈", "unknown": "?"}
GOAL_LABEL = {"milky_way": "은하수", "meteor": "유성우", "stars": "별 관측", "moon_ok": "달빛 무관 관측(달·밝은 별)"}


def abs_time(night: date, hhmm: str | None) -> datetime | None:
    """밤 날짜 기준 시각. 0~11시는 다음 날, 12~23시는 그날."""
    if not hhmm:
        return None
    h, m = (int(x) for x in hhmm.split(":"))
    base = datetime(night.year, night.month, night.day, h, m)
    return base + timedelta(days=1) if h < 12 else base


def _ivs(pairs: list[list[str]]) -> list[tl.Interval]:
    return [(tl.parse_dt(s), tl.parse_dt(e)) for s, e in pairs]


def weather_summary(hours: list[dict]) -> str:
    """'18시 흐림 · 19시 비/눈 · 20~24시 맑음' 처럼 같은 상태를 묶는다."""
    if not hours:
        return ""
    groups: list[list] = []
    for h in hours:
        st = h["state"]
        hour = int(h["at"][11:13])
        if groups and groups[-1][0] == st:
            groups[-1][2] = hour
        else:
            groups.append([st, hour, hour])
    parts = []
    for st, a, b in groups:
        end = (b + 1) % 24 or 24
        span = f"{a:02d}시" if a == b else f"{a:02d}~{end:02d}시"
        parts.append(f"{span} {STATE_LABEL.get(st, st)}")
    return " · ".join(parts)


def judge(
    *,
    night: dict,                       # get_dark_windows 의 nights[] 항목
    moon_policy: str,
    forecast: dict | None,             # get_sky_forecast 결과 (ok/실패 모두) 또는 None(조회 안 함)
    min_observe_min: int,
    leave_by: datetime | None = None,  # 관측지 철수 시한 (귀가 제약·체류 제약 중 이른 것)
    arrive_at: datetime | None = None, # 관측지 도착 가능 시각
    travel: dict | None = None,        # 표시용 이동 정보
    leave_reason: str | None = None,   # 철수 시한의 근거 설명
    hard_end: datetime | None = None,  # 이동 시간을 빼기 전의 시각 제약 (귀가 시각 / 체류 한계)
    busy: list[dict] | None = None,    # 그 밤의 다른 일정 [{title, start, end, block: [s, e]}] (F3023)
) -> dict[str, Any]:
    windows = _ivs(night["windows"])
    dark = (tl.parse_dt(night["dark_start"]), tl.parse_dt(night["dark_end"]))
    time_ok_free = tl.clip(windows, arrive_at, leave_by)
    busy_ivs = [(tl.parse_dt(b["block"][0]), tl.parse_dt(b["block"][1])) for b in (busy or [])]
    time_ok = tl.subtract(time_ok_free, busy_ivs)

    notes: list[str] = []
    reasons: list[str] = []
    weather: dict[str, Any] = {"checked": False, "summary": None, "note": None}

    clear = partly_or_clear = unknown_part = []
    if forecast and forecast.get("ok"):
        hours = forecast["data"]["hours"]
        clear = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours if h["state"] == "clear"])
        partly_or_clear = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours if h["state"] in ("clear", "partly")])
        covered = tl.hourly_to_intervals([tl.parse_dt(h["at"]) for h in hours])
        unknown_part = tl.subtract([dark], covered)
        weather.update(checked=True, summary=weather_summary(hours), covered=forecast["data"]["covered"],
                       hours=[[h["at"], h["state"]] for h in hours])   # 화면의 밤 리본(시간별 하늘)용
        if forecast["meta"].get("partial"):
            weather["note"] = forecast["meta"].get("estimate_note")
            notes.append(weather["note"])
    else:
        unknown_part = [dark]
        if forecast is not None:
            weather["note"] = forecast["error"]["message"] if forecast.get("error") else "예보 조회 실패"
            notes.append(weather["note"])

    min_obs = min_observe_min
    L = lambda ivs: tl.minutes(tl.longest(ivs)) if tl.longest(ivs) else 0  # noqa: E731
    best_clear = tl.intersect(time_ok, clear)
    best_partly = tl.intersect(time_ok, partly_or_clear)
    best_unknown = tl.intersect(time_ok, tl.normalize(partly_or_clear + unknown_part))

    cause = None
    if L(best_clear) >= min_obs:
        status, obs = "ok", tl.longest(best_clear)
    elif L(best_partly) >= min_obs:
        status, obs = "partial", tl.longest(best_partly)
        reasons.append(f"맑은 시간만으로는 {L(best_clear)}분이라, 구름많음 시간을 포함해 {L(best_partly)}분 관측 가능")
    elif L(best_unknown) >= min_obs:
        status, obs = "unknown_weather", tl.longest(best_unknown)
        reasons.append("예보가 없는 시간대가 포함되어 날씨는 확인하지 못함")
    else:
        status, obs = "fail", None
        # 이동 시간을 빼기 전의 시각 제약만 걸었을 때의 길이 -> 원인이 이동 시간인지, 달·어둠인지 가른다
        lw = L(tl.clip(windows, arrive_at, hard_end)) if hard_end else L(windows)
        lt = L(time_ok)
        moon_txt = ", ".join(f"{s[11:16]}~{e[11:16]}" for s, e in night["moon_up"]) or "-"
        limit_txt = f" ({hard_end:%H:%M} 전까지)" if hard_end else ""
        if lw < min_obs:
            dark_len = L(tl.clip([dark], arrive_at, hard_end)) if hard_end else tl.minutes(dark)
            if moon_policy == "avoid" and dark_len >= min_obs:
                cause = "moon"
                reasons.append(f"달 없는 어두운 시간이 {lw}분뿐{limit_txt} — 달이 떠 있는 시간 {moon_txt}")
            else:
                cause = "dark"
                reasons.append(f"완전히 어두운 시간(천문박명 이후)이 {dark_len}분뿐{limit_txt} — 최소 {min_obs}분 필요")
        elif L(time_ok_free) < min_obs:
            cause = "time"
            reasons.append((leave_reason or "시간 제약") + f" → 그 안에 관측 가능한 시간 {L(time_ok_free)}분")
        elif lt < min_obs:
            cause = "schedule"
            names = ", ".join(f"'{b['title']}'({b['start'][11:16]}~{b['end'][11:16]})" for b in busy or [])
            reasons.append(f"그 밤 다른 일정 {names} 때문에 관측 가능한 시간이 {lt}분")
        else:
            cause = "weather"
            reasons.append(f"구름·비로 관측 가능한 시간이 부족 (맑음 {L(best_clear)}분, 구름많음 포함 {L(best_partly)}분)")

    return {
        "night": night["date"],
        "status": status,
        "status_label": STATUS_LABEL[status],
        "cause": cause,
        "observe": [tl.fmt(obs[0]), tl.fmt(obs[1])] if obs else None,
        "observe_minutes": tl.minutes(obs) if obs else 0,
        "clear_minutes": L(best_clear),
        "dark": [night["dark_start"], night["dark_end"]],
        "moon_up": night["moon_up"],
        "moonless": night["windows"] if moon_policy == "avoid" else None,
        "moon_policy": moon_policy,
        "leave_by": tl.fmt(leave_by),
        "arrive_at": tl.fmt(arrive_at),
        "travel": travel or {},
        "weather": weather,
        "busy": [{k: b[k] for k in ("title", "start", "end")} for b in busy or []],
        "reasons": reasons,
        "notes": [n for n in notes if n],
        "min_observe_min": min_obs,
    }


def rank_key(c: dict) -> tuple:
    return (STATUS_RANK[c["status"]], -c["clear_minutes"], -c["observe_minutes"],
            c.get("travel", {}).get("back_min") or 0, c.get("site", {}).get("distance_km") or 0)
