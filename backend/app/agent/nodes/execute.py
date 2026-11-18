"""F3007 Tool 호출 및 결과 통합 — LLM 없이 계획대로 실행한다.

- 앞선 Tool 결과로 다음 Tool 인자를 채운다 (관측지 좌표 -> 출몰시각/예보/길찾기, 천문현상 날짜 -> 밤 날짜)
- Tool 하나가 실패해도 사유를 기록하고 나머지를 진행한다. 키 누락처럼 다시 해도 같은 실패만 즉시 중단.
- 관측지별 작업은 병렬로 수행한다 (응답 시간, NF3005).
"""
from __future__ import annotations

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta

from ...config import env_int, now_kst
from ...domain import timeline as tl
from ...domain.judge import abs_time
from ...tools.base import ToolError
from ...tools.sites import resolve_place
from .common import COORD_TOOLS, FATAL_CODES, call_tool, fatal_from, traced
from .worker_llm import recover

MAX_WORKERS = 4
DEFAULT_NODE = "execute"


def _peak_nights(events: list[dict], today: date) -> list[str]:
    """'극대' 현상 시각 -> 관측할 밤 날짜. 정오 이전 시각이면 전날 밤."""
    out = []
    for e in events:
        if "극대" not in e["name"]:
            continue
        d = date.fromisoformat(e["date"])
        hour = int((e.get("time") or "23:00")[:2])
        night = d - timedelta(days=1) if hour < 12 else d
        if night >= today:
            out.append(night.isoformat())
    return sorted(set(out))[:2]


def _back_trip(em, site: dict, origin: dict, return_by: datetime, rnd: int, memo: dict, node: str = DEFAULT_NODE) -> dict:
    """귀가편 이동 시간. 1차: 귀가 90분 전 출발로 조회 -> 철수 시한 추정 -> 2차: 그 시각 출발로 다시 조회."""
    args = {"from_lat": site["lat"], "from_lon": site["lon"], "to_lat": origin["lat"], "to_lon": origin["lon"]}
    first_dep = return_by - timedelta(minutes=90)
    r1 = call_tool(em, node, "get_drive_time", {**args, "depart_at": tl.fmt(first_dep)}, rnd, memo)
    if not r1["ok"]:
        return {"ok": False, "error": r1["error"]}
    dur = r1["data"]["duration_min"]
    leave = return_by - timedelta(minutes=dur)
    estimated = bool(r1["meta"].get("estimated"))
    if abs((leave - first_dep).total_seconds()) > 30 * 60:
        r2 = call_tool(em, node, "get_drive_time", {**args, "depart_at": tl.fmt(leave)}, rnd, memo)
        if r2["ok"]:
            dur = r2["data"]["duration_min"]
            estimated = bool(r2["meta"].get("estimated"))
    return {"ok": True, "back_min": dur, "distance_km": r1["data"]["distance_km"],
            "leave_by": tl.fmt(return_by - timedelta(minutes=dur)), "estimated": estimated}


def _may_qualify(night: dict, back: dict | None, return_by: datetime | None, cond: dict) -> bool:
    """귀가 제약을 고려해도 최소 관측 시간을 채울 수 있는 구간이 남는가 (하늘 상태는 아직 모름)."""
    min_obs = int(cond.get("min_observe_min") or env_int("MIN_OBSERVE_MIN", 60))
    windows = [(tl.parse_dt(s), tl.parse_dt(e)) for s, e in night["windows"]]
    if return_by:
        if not back or not back.get("ok"):
            return False
        windows = tl.clip(windows, None, tl.parse_dt(back["leave_by"]))
    best = tl.longest(windows)
    return bool(best) and tl.minutes(best) >= min_obs


def _site_work(em, site: dict, rnd: int, ex: dict, cond: dict, tools: set[str], origin: dict | None, memo: dict,
               node: str = DEFAULT_NODE) -> dict:
    run = {"round": rnd, "site": site, "moon_policy": ex["moon_policy"], "nights": [],
           "forecast": {}, "back": {}, "go": {}, "go_est": {}, "errors": [], "fatal": None, "dark_meta": {}}
    if "get_dark_windows" in tools:
        res = call_tool(em, node, "get_dark_windows",
                        {"lat": site["lat"], "lon": site["lon"], "dates": ex.get("nights"), "moon_policy": ex["moon_policy"]}, rnd, memo)
        if res["ok"]:
            run["nights"] = res["data"]["nights"]
            run["dark_meta"] = {k: res["meta"].get(k) for k in ("defaulted", "default_note", "failed")}
        else:
            run["fatal"] = fatal_from(res, "get_dark_windows")
            run["errors"].append({"tool": "get_dark_windows", **res["error"]})
            return run
    night_dates = [n["date"] for n in run["nights"]] or (ex.get("nights") or [now_kst().date().isoformat()])

    if "get_sky_forecast" in tools:
        for n in night_dates:
            res = call_tool(em, node, "get_sky_forecast", {"lat": site["lat"], "lon": site["lon"], "date": n}, rnd, memo)
            run["forecast"][n] = {k: res.get(k) for k in ("ok", "data", "error", "meta")}
            if not res["ok"]:
                if fatal_from(res, "get_sky_forecast"):
                    run["fatal"] = fatal_from(res, "get_sky_forecast")
                    return run
                run["errors"].append({"tool": "get_sky_forecast", "night": n, **res["error"]})

    if "get_drive_time" in tools and origin:
        for night in run["nights"]:
            n = night["date"]
            nd = date.fromisoformat(n)
            rb = abs_time(nd, cond.get("return_by"))
            if rb:
                windows = [(tl.parse_dt(s), tl.parse_dt(e)) for s, e in night["windows"]]
                # 귀가 시각 전에 시작하는 관측 구간이 없으면 이동 시간과 관계없이 불충족 -> 호출 생략
                if any(s < rb for s, _ in windows):
                    back = _back_trip(em, site, origin, rb, rnd, memo, node)
                    run["back"][n] = back
                    if not back["ok"]:
                        if back["error"]["code"] in FATAL_CODES:
                            run["fatal"] = {**back["error"], "source": "get_drive_time"}
                            return run
                        run["errors"].append({"tool": "get_drive_time", "night": n, **back["error"]})
            dep = abs_time(nd, cond.get("depart_after"))
            if dep:
                res = call_tool(em, node, "get_drive_time",
                                {"from_lat": origin["lat"], "from_lon": origin["lon"], "to_lat": site["lat"],
                                 "to_lon": site["lon"], "depart_at": tl.fmt(dep)}, rnd, memo)
                if res["ok"]:
                    run["go"][n] = {"ok": True, "go_min": res["data"]["duration_min"], "arrive_at": res["data"]["arrive_at"]}
                else:
                    run["go"][n] = {"ok": False, "error": res["error"]}
                    run["errors"].append({"tool": "get_drive_time", "night": n, **res["error"]})
            elif night["windows"] and _may_qualify(night, run["back"].get(n), rb, cond):
                # 출발 시각을 말하지 않았으면 가는 길 이동 시간을 실측해 '늦어도 몇 시 출발'을 역산한다 (F3008)
                # 철수 시한 안에 최소 관측 시간을 못 채우는 밤은 어차피 불충족이라 호출을 생략한다 (NF3005)
                first = tl.parse_dt(night["windows"][0][0])
                res = call_tool(em, node, "get_drive_time",
                                {"from_lat": origin["lat"], "from_lon": origin["lon"], "to_lat": site["lat"],
                                 "to_lon": site["lon"], "depart_at": tl.fmt(first - timedelta(minutes=90))}, rnd, memo)
                if res["ok"]:
                    run["go_est"][n] = {"go_min": res["data"]["duration_min"]}
    return run


def _execute(state: dict, config, em) -> dict:
    """단일 Agent 의 execute 노드이자, Planner·Worker 구조(F3021)의 Worker 노드."""
    pw = state.get("agent_mode") == "planner_worker"
    node = "worker" if pw else DEFAULT_NODE
    tasks = {t["tool"]: t for t in (state.get("task_list") or [])}
    escalations: list[dict] = []
    ex = dict(state["exec"])
    cond = state["conditions"]
    tools = {p["tool"] for p in state["plan"]}
    errors = list(state.get("errors") or [])
    site_runs = list(state.get("site_runs") or [])
    extra = dict(state.get("extra") or {})
    rnd = ex["round"]
    notes = list(state.get("notes") or [])
    memo = state.get("tool_memo")
    if memo is None:
        memo = {}

    # 1) 출발지 좌표 — 사용자가 말한 값을 좌표로 바꾸는 일이라 Tool 이 아니라 실행 흐름이 직접 처리
    origin = state.get("origin")
    if cond.get("origin") and origin is None:
        try:
            origin = resolve_place(cond["origin"])
            em.emit("origin_resolved", node, query=cond["origin"], origin=origin)
        except ToolError as e:
            if e.code in FATAL_CODES:
                return {"fatal": {"code": e.code, "message": e.message, "source": "kakao_local"}}
            errors.append({"step": "origin", "code": e.code, "message": e.message})

    # 1-1) 관측 지식 문서 검색 (RAG, F3022)
    if "search_astro_guide" in tools and "guide" not in extra:
        res = call_tool(em, node, "search_astro_guide", {"query": state["message"][:200], "k": 4}, rnd, memo)
        extra["guide"] = {k: res.get(k) for k in ("ok", "data", "error", "meta")}
        if not res["ok"]:
            if fatal_from(res, "search_astro_guide"):
                return {"fatal": fatal_from(res, "search_astro_guide")}
            errors.append({"tool": "search_astro_guide", **res["error"]})

    # 2) 천문현상 — 날짜를 정하지 않은 유성우 요청이면 극대일 밤을 후보 날짜로
    if "get_astro_events" in tools and "events" not in extra:
        now = now_kst()
        first = (ex.get("nights") or [None])[0]
        months = [(int(first[:4]), int(first[5:7]))] if first else [(now.year, now.month), ((now.year + now.month // 12), now.month % 12 + 1)]
        kw = "유성우" if cond.get("goal") == "meteor" else None
        for y, m in months:
            res = call_tool(em, node, "get_astro_events", {"year": y, "month": m, "keyword": kw}, rnd, memo)
            if res["ok"]:
                extra.setdefault("events", []).append(res["data"])
                if state["intent"] == "PLAN" and not ex.get("nights") and kw:
                    nights = _peak_nights(res["data"]["events"], now.date())
                    if nights:
                        ex["nights"], ex["nights_from_events"] = nights, True
                        em.emit("nights_from_events", node, nights=nights)
                        break
            else:
                if fatal_from(res, "get_astro_events"):
                    return {"fatal": fatal_from(res, "get_astro_events")}
                errors.append({"tool": "get_astro_events", **res["error"]})
        extra.setdefault("events", [])

    # 3) 관측지
    sites: list[dict] = []
    if ex.get("reuse_sites"):
        sites = ex.get("last_sites", [])
        em.emit("sites_reused", node, round=rnd, sites=[s["name"] for s in sites])
    elif "search_observation_sites" in tools:
        args = {"query": ex["query"], "observatory_only": ex["observatory_only"],
                "exclude_ids": ex["exclude_ids"], "size": ex["site_size"]}
        if origin:
            args.update(origin_lat=origin["lat"], origin_lon=origin["lon"])
            if ex.get("min_km"):
                args["min_km"] = ex["min_km"]
            if ex.get("max_km"):
                args["max_km"] = ex["max_km"]
        task = tasks.get("search_observation_sites", {})
        tid = task.get("task_id")
        res = call_tool(em, node, "search_observation_sites", args, rnd, memo, task_id=tid)
        if pw and os.getenv("FAULT_INJECT") == "repeat_call" and not state.get("rebuilt_by_verification"):
            # 검증용 결함 주입: 같은 호출을 한 번 더 (로깅 Agent 가 반복 호출로 잡아내야 함)
            em.emit("fault_injected", node, kind="repeat_call", tool="search_observation_sites")
            call_tool(em, node, "search_observation_sites", args, rnd, None, task_id=tid)
        if not res["ok"] and pw and not fatal_from(res, "search_observation_sites"):
            fixed = task.get("fixed", [])
            res, esc, _ = recover(em, node, "search_observation_sites", args, fixed, res, rnd, memo, tid or "t?")
            if esc:
                escalations.append(esc)
        if res["ok"]:
            sites = res["data"]["sites"]
        else:
            if fatal_from(res, "search_observation_sites"):
                return {"fatal": fatal_from(res, "search_observation_sites")}
            errors.append({"tool": "search_observation_sites", "round": rnd, **res["error"]})
    elif tools & COORD_TOOLS:
        loc = cond.get("site_name") or cond.get("region") or cond.get("origin")
        if loc:
            try:
                place = origin if (origin and loc == cond.get("origin")) else resolve_place(loc)
                sites = [{"site_id": f"place:{place['name']}", "name": place["name"], "address": place.get("address"),
                          "lat": place["lat"], "lon": place["lon"], "url": None, "distance_km": None}]
            except ToolError as e:
                if e.code in FATAL_CODES:
                    return {"fatal": {"code": e.code, "message": e.message, "source": "kakao_local"}}
                errors.append({"step": "location", "code": e.code, "message": e.message})

    ex["exclude_ids"] = list(dict.fromkeys(ex["exclude_ids"] + [s["site_id"] for s in sites]))
    ex["last_sites"] = sites
    ex["round_site_count"] = len(sites)

    # 4) 관측지별 출몰시각 · 예보 · 이동 시간 (병렬)
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        runs = list(pool.map(lambda s: _site_work(em, s, rnd, ex, cond, tools, origin, memo, node), sites))
    for r in runs:
        if r.get("fatal"):
            return {"fatal": r["fatal"]}
        errors.extend({**e, "site": r["site"]["name"], "round": rnd} for e in r["errors"])
        if r["dark_meta"].get("default_note") and r["dark_meta"]["default_note"] not in notes:
            notes.append(r["dark_meta"]["default_note"])
    site_runs.extend(runs)

    # 5) 그 밤의 다른 일정 (F3023) — 관측지와 무관하므로 밤마다 한 번
    if "get_schedule" in tools:
        night_dates = sorted({n["date"] for r in runs for n in r["nights"]}) \
            or (cond.get("nights") or [now_kst().date().isoformat()])
        sched = dict(extra.get("schedule") or {})
        for n in night_dates:
            res = call_tool(em, node, "get_schedule", {"date": n}, rnd, memo)
            if res["ok"]:
                sched[n] = res["data"]["events"]
            else:
                errors.append({"tool": "get_schedule", "night": n, **res["error"]})
        extra["schedule"] = sched

    # 6) 볼거리 — 사실 조회는 여기서 밤마다 어두운 시간으로 계산. 관측 계획은 판단 뒤 targets 단계에서 추천 후보만
    if "get_sky_targets" in tools and state["intent"] != "PLAN":
        for r in runs:
            r["targets"] = {}
            for night in r["nights"]:
                if not (night.get("dark_start") and night.get("dark_end")):
                    continue
                res = call_tool(em, node, "get_sky_targets",
                                {"lat": r["site"]["lat"], "lon": r["site"]["lon"],
                                 "start": night["dark_start"], "end": night["dark_end"]}, rnd, memo)
                if res["ok"]:
                    r["targets"][night["date"]] = res["data"]
                else:
                    errors.append({"tool": "get_sky_targets", "night": night["date"], "site": r["site"]["name"], **res["error"]})

    out = {"exec": ex, "origin": origin, "site_runs": site_runs, "extra": extra, "errors": errors, "notes": notes,
           "tool_memo": memo}
    if pw:
        # Worker -> Planner 수행 결과 (정해진 형식)
        report = worker_report(em, rnd, state.get("task_list") or [], escalations)
        em.emit("worker_report", node, **report)
        out.update(worker_report=report, escalations=escalations)
    return out


def worker_report(em, rnd: int, task_list: list[dict], escalations: list[dict]) -> dict:
    by_tool: dict[str, dict] = {}
    for e in em.trace:
        p = e["payload"]
        if p.get("round") != rnd or e["type"] not in ("tool_result", "tool_reused"):
            continue
        r = by_tool.setdefault(p["tool"], {"done": 0, "failed": 0, "reused": 0, "retries": 0})
        if e["type"] == "tool_reused":
            r["reused"] += 1
        elif p["ok"]:
            r["done"] += 1
        else:
            r["failed"] += 1
        if "#retry" in (p.get("task_id") or ""):
            r["retries"] += 1
    tasks = []
    for t in task_list:
        r = by_tool.get(t["tool"], {"done": 0, "failed": 0, "reused": 0, "retries": 0})
        status = "done" if (r["done"] or r["reused"]) else ("failed" if r["failed"] else "not_run")
        if status == "not_run" and t["tool"] == "get_sky_targets":
            status = "after_judge"      # 관측 계획에서는 판단이 끝난 뒤 추천 후보에 대해 수행
        tasks.append({"task_id": t["task_id"], "tool": t["tool"], "status": status, **r})
    return {"round": rnd, "tasks": tasks, "escalations": escalations}


execute = traced("execute")(_execute)
worker = traced("worker")(_execute)


def route_after_execute(state: dict) -> str:
    return "respond" if state.get("fatal") else "judge"


def route_after_worker(state: dict) -> str:
    return "respond" if state.get("fatal") else "verify"
