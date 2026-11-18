"""관측 계획 저장소 (F3015, F3016).

같은 밤 날짜에 시간이 겹치는 계획이 있으면 저장은 하고 겹치는 계획을 함께 돌려준다.
겹침 구간 = [출발 시각(없으면 관측 시작), 귀가 시각(없으면 관측 종료)).
"""
from __future__ import annotations

import json
from typing import Any

from ..config import now_kst
from .db import connect

FIELDS = ["title", "site_name", "site_address", "site_lat", "site_lon", "site_url", "night_date",
          "observe_start", "observe_end", "depart_at", "return_at", "goal", "status", "basis", "memo"]
REQUIRED = ["site_name", "night_date", "observe_start", "observe_end"]


class PlanValidationError(ValueError):
    pass


def _row(r) -> dict:
    d = dict(r)
    d["basis"] = json.loads(d.pop("basis_json") or "null")
    return d


def _span(p: dict) -> tuple[str, str]:
    return (p.get("depart_at") or p["observe_start"], p.get("return_at") or p["observe_end"])


def _validate(p: dict) -> None:
    missing = [k for k in REQUIRED if not p.get(k)]
    if missing:
        raise PlanValidationError(f"필수 값 누락: {', '.join(missing)}")
    if p["observe_end"] <= p["observe_start"]:
        raise PlanValidationError("관측 종료 시각이 시작 시각보다 빠릅니다")
    if p["observe_start"][:10] < p["night_date"]:
        raise PlanValidationError("관측 시작 시각이 밤 날짜보다 이릅니다")


def find_overlaps(p: dict, exclude_id: int | None = None) -> list[dict]:
    s, e = _span(p)
    with connect() as c:
        rows = c.execute("SELECT * FROM plans WHERE night_date = ?", (p["night_date"],)).fetchall()
    out = []
    for r in rows:
        other = _row(r)
        if exclude_id is not None and other["id"] == exclude_id:
            continue
        os_, oe = _span(other)
        if s < oe and os_ < e:
            out.append({"id": other["id"], "title": other["title"], "span": [os_, oe]})
    return out


def create(data: dict[str, Any]) -> tuple[dict, list[dict]]:
    p = {k: data.get(k) for k in FIELDS}
    p["title"] = p["title"] or f'{p.get("site_name")} {p.get("night_date")} 관측'
    _validate(p)
    overlaps = find_overlaps(p)
    now = now_kst().isoformat(timespec="seconds")
    with connect() as c:
        cur = c.execute(
            """INSERT INTO plans (title, site_name, site_address, site_lat, site_lon, site_url, night_date,
               observe_start, observe_end, depart_at, return_at, goal, status, basis_json, memo, created_at, updated_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
            (p["title"], p["site_name"], p["site_address"], p["site_lat"], p["site_lon"], p["site_url"], p["night_date"],
             p["observe_start"], p["observe_end"], p["depart_at"], p["return_at"], p["goal"], p["status"],
             json.dumps(p["basis"], ensure_ascii=False) if p["basis"] is not None else None, p["memo"], now, now),
        )
        new_id = cur.lastrowid
    return get(new_id), overlaps


def list_plans(night_date: str | None = None) -> list[dict]:
    with connect() as c:
        if night_date:
            rows = c.execute("SELECT * FROM plans WHERE night_date = ? ORDER BY observe_start", (night_date,)).fetchall()
        else:
            rows = c.execute("SELECT * FROM plans ORDER BY night_date, observe_start").fetchall()
    return [_row(r) for r in rows]


def get(plan_id: int) -> dict | None:
    with connect() as c:
        r = c.execute("SELECT * FROM plans WHERE id = ?", (plan_id,)).fetchone()
    return _row(r) if r else None


def update(plan_id: int, changes: dict[str, Any]) -> tuple[dict, list[dict]] | None:
    cur = get(plan_id)
    if cur is None:
        return None
    merged = {**cur, **{k: v for k, v in changes.items() if k in FIELDS}}
    _validate(merged)
    overlaps = find_overlaps(merged, exclude_id=plan_id)
    now = now_kst().isoformat(timespec="seconds")
    cols = [k for k in FIELDS if k in changes]
    if cols:
        sets = ", ".join(f"{'basis_json' if k == 'basis' else k} = ?" for k in cols)
        vals = [json.dumps(changes[k], ensure_ascii=False) if k == "basis" else changes[k] for k in cols]
        with connect() as c:
            c.execute(f"UPDATE plans SET {sets}, updated_at = ? WHERE id = ?", (*vals, now, plan_id))
    return get(plan_id), overlaps


def delete(plan_id: int) -> bool:
    with connect() as c:
        cur = c.execute("DELETE FROM plans WHERE id = ?", (plan_id,))
    return cur.rowcount > 0
