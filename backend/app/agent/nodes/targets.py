"""관측 대상 — 판단이 끝난 뒤, 추천 후보의 관측 구간에 실제로 볼 수 있는 천체를 붙인다 (LLM 없음).

계획 단계에서 정한 get_sky_targets 를 추천 후보(불충족 제외, 상위 3곳)에 대해서만 수행한다.
같은 관측지·같은 구간은 실행 안 재사용(memo)으로 한 번만 계산한다.
"""
from __future__ import annotations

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
    for c in rec:
        site = c["site"]
        res = call_tool(em, node, "get_sky_targets",
                        {"lat": site["lat"], "lon": site["lon"], "start": c["observe"][0], "end": c["observe"][1], "limit": 8},
                        rnd, memo, task_id=tid)
        if res["ok"]:
            c["targets"] = res["data"]["targets"]
            c["targets_moon"] = res["data"]["moon"]
        else:
            errors.append({"tool": "get_sky_targets", "site": site["name"], "night": c["night"], **res["error"]})
    return {"candidates": cands, "errors": errors, "tool_memo": memo}
