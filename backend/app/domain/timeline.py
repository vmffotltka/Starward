"""시간 구간 연산. 관측 가능 시간 계산(F3008)의 기반.

구간은 (start, end) datetime 튜플이고 [start, end) 로 본다.
모델 판단이 필요 없는 계산이므로 Tool 이 아니라 순수 함수로 둔다.
"""
from __future__ import annotations

from datetime import datetime, timedelta

Interval = tuple[datetime, datetime]


def normalize(ivs: list[Interval]) -> list[Interval]:
    """정렬 + 겹치거나 맞닿은 구간 병합 + 빈 구간 제거."""
    out: list[Interval] = []
    for s, e in sorted(i for i in ivs if i[1] > i[0]):
        if out and s <= out[-1][1]:
            out[-1] = (out[-1][0], max(out[-1][1], e))
        else:
            out.append((s, e))
    return out


def intersect(a: list[Interval], b: list[Interval]) -> list[Interval]:
    a, b = normalize(a), normalize(b)
    out, i, j = [], 0, 0
    while i < len(a) and j < len(b):
        s, e = max(a[i][0], b[j][0]), min(a[i][1], b[j][1])
        if s < e:
            out.append((s, e))
        if a[i][1] < b[j][1]:
            i += 1
        else:
            j += 1
    return out


def subtract(a: list[Interval], b: list[Interval]) -> list[Interval]:
    out = []
    b = normalize(b)
    for s, e in normalize(a):
        cur = s
        for bs, be in b:
            if be <= cur or bs >= e:
                continue
            if bs > cur:
                out.append((cur, bs))
            cur = max(cur, be)
        if cur < e:
            out.append((cur, e))
    return out


def clip(ivs: list[Interval], start: datetime | None = None, end: datetime | None = None) -> list[Interval]:
    bound = (start or datetime.min, end or datetime.max)
    return intersect(ivs, [bound])


def minutes(iv: Interval) -> int:
    return int((iv[1] - iv[0]).total_seconds() // 60)


def total_minutes(ivs: list[Interval]) -> int:
    return sum(minutes(i) for i in normalize(ivs))


def longest(ivs: list[Interval]) -> Interval | None:
    ivs = normalize(ivs)
    return max(ivs, key=minutes) if ivs else None


def moon_up_intervals(start: datetime, end: datetime, events: list[tuple[datetime, str]]) -> list[Interval] | None:
    """[start, end) 안에서 달이 떠 있는 구간.

    events: (시각, "rise"|"set") 목록. start 시점의 달 상태는 그 전 마지막 사건으로 정하고,
    그 전 사건이 없으면 첫 사건의 반대로 추론한다. 사건이 하나도 없으면 None(판단 불가).
    """
    ev = sorted(events)
    if not ev:
        return None
    before = [e for e in ev if e[0] <= start]
    if before:
        up = before[-1][1] == "rise"
    else:
        up = ev[0][1] == "set"
    out: list[Interval] = []
    cur = start if up else None
    for t, kind in ev:
        if t <= start:
            continue
        if t >= end:
            break
        if kind == "rise" and cur is None:
            cur = t
        elif kind == "set" and cur is not None:
            out.append((cur, t))
            cur = None
    if cur is not None:
        out.append((cur, end))
    return out


def hourly_to_intervals(hours: list[datetime]) -> list[Interval]:
    """정시 목록 -> 1시간 구간 병합."""
    return normalize([(h, h + timedelta(hours=1)) for h in hours])


def fmt(dt: datetime | None) -> str | None:
    return dt.strftime("%Y-%m-%dT%H:%M") if dt else None


def to_json(ivs: list[Interval]) -> list[list[str]]:
    return [[fmt(s), fmt(e)] for s, e in normalize(ivs)]


def parse_dt(s: str) -> datetime:
    return datetime.strptime(s, "%Y-%m-%dT%H:%M")
