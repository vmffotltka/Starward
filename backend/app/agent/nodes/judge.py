"""F3008 제약 적합성 판단 + F3009 재계획 여부 결정 (규칙, LLM 없음)."""
from __future__ import annotations

from collections import Counter
from datetime import date, timedelta

from ...domain import timeline as tl
from ...domain.judge import GOAL_LABEL, STATUS_LABEL, abs_time, judge, rank_key
from .common import max_replan, min_observe_default, traced

# 원인 -> 시도할 재계획 전략 (앞에서부터, 적용 가능한 것 중 아직 안 쓴 것)
STRATEGIES = {
    "time": ["closer_sites", "other_nights", "lower_goal"],
    "moon": ["other_nights", "lower_goal"],
    "dark": ["other_nights"],          # 시각 제약 안의 어둠 길이는 관측지가 가까워져도 늘지 않는다
    "weather": ["other_sites", "other_nights"],
    "weather_unknown": ["other_nights"],
    "no_site": ["widen_sites"],
    "no_route": ["other_sites"],
    "schedule": ["other_nights"],      # 다른 일정은 사용자가 정한 것이라 날짜만 바꿔 본다
}
CAUSE_PRIORITY = ["time", "moon", "dark", "schedule", "weather", "no_route", "weather_unknown", "no_site"]
CAUSE_LABEL = {"time": "이동·귀가 시간", "moon": "달빛", "dark": "어두운 시간 부족", "weather": "구름·비",
               "schedule": "다른 일정",
               "weather_unknown": "예보 없음", "no_site": "관측지 없음", "no_route": "경로 없음"}
STRATEGY_LABEL = {
    "closer_sites": "더 가까운 관측지로 다시 찾기",
    "other_sites": "다른 관측지로 다시 찾기",
    "widen_sites": "거리 조건을 풀어 관측지 다시 찾기",
    "other_nights": "다른 날짜(다음 밤들)로 다시 찾기",
    "lower_goal": "목표 낮추기 — 달빛과 무관한 관측(달·밝은 별)으로 다시 판단",
}


def _busy_blocks(state: dict, night: str, travel_min: int | None) -> list[dict]:
    """그 밤의 다른 일정을 관측 불가 구간으로. 이동 시간을 알면 일정 앞뒤로 그만큼 더 비운다."""
    sched = (state.get("extra") or {}).get("schedule", {}).get(night) or []
    pad = timedelta(minutes=travel_min or 0)
    out = []
    for e in sched:
        if e.get("plan_id"):
            # 이 플래너가 등록한 관측 계획 일정은 '다른 일정'이 아니다 (계획 간 겹침은 저장 시 따로 알림)
            continue
        s, en = tl.parse_dt(e["start"]), tl.parse_dt(e["end"])
        out.append({"title": e["title"], "start": e["start"], "end": e["end"],
                    "block": [tl.fmt(s - pad), tl.fmt(en + pad)]})
    return out


def build_candidates(state: dict) -> list[dict]:
    cond = state["conditions"]
    min_obs = int(cond.get("min_observe_min") or min_observe_default())
    out = []
    for run in state.get("site_runs", []):
        site = run["site"]
        for night in run["nights"]:
            n = night["date"]
            nd = date.fromisoformat(n)
            rb = abs_time(nd, cond.get("return_by"))
            su = abs_time(nd, cond.get("stay_until"))
            hard_end = min([t for t in (rb, su) if t], default=None)
            leave_by, leave_reason, travel = None, None, {}
            back = run["back"].get(n)
            if rb:
                if back and back.get("ok"):
                    leave_by = tl.parse_dt(back["leave_by"])
                    travel.update(back_min=back["back_min"], back_distance_km=back["distance_km"])
                    leave_reason = f"{cond['return_by']} 귀가하려면 귀가 이동 {back['back_min']}분 → {leave_by:%H:%M}에 철수"
                else:
                    leave_by, leave_reason = rb, f"{cond['return_by']} 귀가 시각"
            if su and (leave_by is None or su < leave_by):
                leave_by, leave_reason = su, f"관측지 체류 한계 {cond['stay_until']}"
            arrive = None
            go = run["go"].get(n)
            if go and go.get("ok"):
                arrive = tl.parse_dt(go["arrive_at"])
                travel.update(go_min=go["go_min"], arrive_at=go["arrive_at"])

            busy = _busy_blocks(state, n, travel.get("back_min") or travel.get("go_min"))
            c = judge(night=night, moon_policy=run["moon_policy"], forecast=run["forecast"].get(n),
                      min_observe_min=min_obs, leave_by=leave_by, arrive_at=arrive, travel=travel,
                      leave_reason=leave_reason, hard_end=hard_end, busy=busy)
            if busy and not (travel.get("back_min") or travel.get("go_min")):
                c["notes"].append("다른 일정 앞뒤의 이동 시간은 확인하지 못해 일정 시간만 제외함")
            if rb and back and not back.get("ok"):
                c.update(status="fail", status_label=STATUS_LABEL["fail"], cause="no_route", observe=None,
                         observe_minutes=0, reasons=[f"귀가 경로를 확인하지 못함 ({back['error']['message']})"])
            if back and back.get("estimated"):
                c["notes"].append("귀가 이동 시간은 지금 출발 기준으로 조회된 값(추정)")
            est = run.get("go_est", {}).get(n)
            if est and c["observe"] and "go_min" not in c["travel"]:
                # 관측 시작에 맞춰 도착하려면 늦어도 언제 출발해야 하는지 역산 (실측 이동 시간 기준)
                c["travel"] = {**c["travel"], "go_min": est["go_min"],
                               "depart_by": tl.fmt(tl.parse_dt(c["observe"][0]) - timedelta(minutes=est["go_min"]))}
            goal = "moon_ok" if run["moon_policy"] == "ignore" else (cond.get("goal") or "stars")
            origin = state.get("origin")
            c.update(candidate_id=f'{site["site_id"]}@{n}#{run["round"]}', round=run["round"], site=site,
                     goal=goal, goal_label=GOAL_LABEL.get(goal, goal),
                     origin={k: origin.get(k) for k in ("name", "lat", "lon")} if origin else None)
            out.append(c)
    out.sort(key=rank_key)
    return out


def _dominant_cause(state: dict, cands: list[dict]) -> str | None:
    rnd = state["exec"]["round"]
    cur = [c for c in cands if c["round"] == rnd]
    if not cur:
        return "no_site" if state["exec"].get("round_site_count", 0) == 0 else None
    if any(c["status"] == "partial" for c in cur):
        return "weather"
    if any(c["status"] == "unknown_weather" for c in cur):
        return "weather_unknown"
    counts = Counter(c["cause"] for c in cur if c["status"] == "fail" and c["cause"])
    if not counts:
        return None
    top = max(counts.values())
    return next(c for c in CAUSE_PRIORITY if counts.get(c) == top)


def _applicable(strategy: str, state: dict, cands: list[dict]) -> bool:
    cond, ex = state["conditions"], state["exec"]
    site_fixed = bool(cond.get("site_name"))
    if strategy == "closer_sites":
        cur = [c["site"].get("distance_km") for c in cands if c["round"] == ex["round"] and c["site"].get("distance_km")]
        return bool(state.get("origin")) and not site_fixed and bool(cur) and min(cur) > 3
    if strategy in ("other_sites",):
        return not site_fixed
    if strategy == "widen_sites":
        return not site_fixed and bool(ex.get("min_km"))
    if strategy == "other_nights":
        return not ex.get("nights_fixed") and not ex.get("nights_from_events")
    if strategy == "lower_goal":
        return ex["moon_policy"] == "avoid" and cond.get("goal") != "meteor"
    return False


@traced("judge")
def judge_node(state: dict, config, em) -> dict:
    if state["intent"] != "PLAN":
        return {"need_replan": False, "candidates": []}
    cands = build_candidates(state)
    rnd = state["exec"]["round"]
    for c in (x for x in cands if x["round"] == rnd):
        em.emit("judgment", "judge", candidate_id=c["candidate_id"], site=c["site"]["name"], night=c["night"],
                status=c["status"], cause=c["cause"], observe=c["observe"], observe_minutes=c["observe_minutes"],
                reasons=c["reasons"], round=rnd)

    count = state.get("replan_count", 0)
    used = state.get("used_strategies", [])
    if any(c["status"] == "ok" for c in cands):
        return {"candidates": cands, "need_replan": False, "stop_reason": "satisfied"}

    cause = _dominant_cause(state, cands)
    if count >= max_replan():
        em.emit("replan_stop", "judge", reason="limit", replan_count=count, cause=cause)
        return {"candidates": cands, "need_replan": False, "stop_reason": "limit"}
    strategy = next((s for s in STRATEGIES.get(cause, []) if s not in used and _applicable(s, state, cands)), None)
    if strategy is None:
        em.emit("replan_stop", "judge", reason="no_strategy", cause=cause, used=used)
        return {"candidates": cands, "need_replan": False, "stop_reason": "no_strategy" if cause else "no_replannable"}
    ex = {**state["exec"], "next_strategy": strategy, "last_cause": cause}
    return {"candidates": cands, "need_replan": True, "exec": ex}


def route_after_judge(state: dict) -> str:
    from .targets import wants_targets
    if state.get("need_replan"):
        return "replan"
    return "targets" if wants_targets(state) else "respond"


@traced("replan")
def replan(state: dict, config, em) -> dict:
    """규칙으로 고른 전략을 실행 파라미터에 반영한다. 사용자가 명시한 값(날짜·출발지·귀가 시각·관측지)은 바꾸지 않는다."""
    ex = dict(state["exec"])
    strategy, cause = ex.pop("next_strategy"), ex.get("last_cause")
    cands = state.get("candidates", [])
    cur_sites = [c["site"] for c in cands if c["round"] == ex["round"]]
    change: dict = {}
    ex["reuse_sites"] = False
    if strategy == "closer_sites":
        nearest = min(s["distance_km"] for s in cur_sites if s.get("distance_km"))
        ex["min_km"], ex["max_km"] = None, round(nearest * 0.8, 1)
        change = {"min_km": None, "max_km": ex["max_km"]}
    elif strategy == "other_sites":
        change = {"exclude_ids": len(ex["exclude_ids"])}
    elif strategy == "widen_sites":
        ex["min_km"] = None
        change = {"min_km": None}
    elif strategy == "other_nights":
        seen = sorted({c["night"] for c in cands})
        start = date.fromisoformat(seen[-1]) + timedelta(days=1) if seen else None
        if start:
            ex["nights"] = [(start + timedelta(days=i)).isoformat() for i in range(3)]
        ex["reuse_sites"] = True
        change = {"nights": ex["nights"]}
    elif strategy == "lower_goal":
        ex["moon_policy"] = "ignore"
        ex["reuse_sites"] = True
        change = {"moon_policy": "ignore"}

    ex["round"] += 1
    count = state.get("replan_count", 0) + 1
    entry = {"round": ex["round"], "cause": cause, "cause_label": CAUSE_LABEL.get(cause, cause),
             "strategy": strategy, "strategy_label": STRATEGY_LABEL[strategy], "change": change}
    em.emit("replan", "replan", replan_count=count, decided_by="rule", **entry)
    return {"exec": ex, "replan_count": count,
            "replan_history": [*state.get("replan_history", []), entry],
            "used_strategies": [*state.get("used_strategies", []), strategy],
            "need_replan": False}
