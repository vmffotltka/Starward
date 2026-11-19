"""관측 대상 — 판단이 끝난 뒤, 추천 후보의 관측 구간에 실제로 볼 수 있는 천체를 붙인다 (LLM 없음).

계획 단계에서 정한 get_sky_targets 를 추천 후보(불충족 제외, 상위 3곳)에 대해서만 수행한다.
같은 관측지·같은 구간은 실행 안 재사용(memo)으로 한 번만 계산한다.
"""
from __future__ import annotations

from ...tools.sky_targets import find_requested
from .common import call_tool, traced

TOP_N = 3


def wants_targets(state: dict) -> bool:
    return (state.get("intent") == "PLAN" and any(p["tool"] == "get_sky_targets" for p in state.get("plan", []))
            and any(c["status"] != "fail" and c.get("observe") for c in state.get("candidates", [])))


@traced("targets")
def targets(state: dict, config, em) -> dict:
    node = "targets"
    memo = state.get("tool_memo") or {}
    errors = list(state.get("errors") or [])
    cands = [dict(c) for c in state.get("candidates", [])]
    rnd = (state.get("exec") or {}).get("round")
    tid = next((t["task_id"] for t in state.get("task_list") or [] if t["tool"] == "get_sky_targets"), None)
    rec = [c for c in cands if c["status"] != "fail" and c.get("observe")][:TOP_N]
    wanted = find_requested(state.get("message", ""))       # 사용자가 콕 집어 말한 천체 (예: 목성)
    for c in rec:
        site = c["site"]
        res = call_tool(em, node, "get_sky_targets",
                        {"lat": site["lat"], "lon": site["lon"], "start": c["observe"][0], "end": c["observe"][1], "limit": 20},
                        rnd, memo, task_id=tid)
        if res["ok"]:
            c["targets"] = res["data"]["targets"][:8]
            c["targets_moon"] = res["data"]["moon"]
        else:
            errors.append({"tool": "get_sky_targets", "site": site["name"], "night": c["night"], **res["error"]})
            continue
        if wanted:
            c["requested"] = _requested_status(em, node, c, wanted, res["data"]["targets"], rnd, memo, tid)
    return {"candidates": cands, "errors": errors, "tool_memo": memo}


def _requested_status(em, node, c, wanted, in_window, rnd, memo, tid) -> list[dict]:
    """요청한 천체가 관측 구간에 보이는가. 안 보이면 그 밤 전체(어두운 시간)에서 언제 가장 높이 뜨는지 찾는다."""
    out = []
    whole = None
    for w in wanted:
        hit = next((t for t in in_window if t.get("key") == w["key"]), None)
        if hit:
            out.append({**w, "in_window": True, **{k: hit[k] for k in ("best_at", "alt", "dir", "visible")}})
            continue
        if whole is None and c.get("dark"):
            r = call_tool(em, node, "get_sky_targets", {"lat": c["site"]["lat"], "lon": c["site"]["lon"],
                                                         "start": c["dark"][0], "end": c["dark"][1], "limit": 20}, rnd, memo, task_id=tid)
            whole = r["data"]["targets"] if r["ok"] else []
        later = next((t for t in (whole or []) if t.get("key") == w["key"]), None)
        out.append({**w, "in_window": False, **({k: later[k] for k in ("best_at", "alt", "dir", "visible")} if later else {"not_up": True})})
    return out
