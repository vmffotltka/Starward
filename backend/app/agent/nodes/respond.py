"""F3011 최종 응답 생성. 숫자는 계산 결과를 그대로 쓰고, LLM 은 문장만 만든다.

LLM 호출이 실패하면 규칙 템플릿으로 응답한다 (서비스 중단 없음, NF3003).
"""
from __future__ import annotations

import json
from concurrent.futures import ThreadPoolExecutor

from ...config import API_KEY_NAMES
from ..suggest import llm_follow_ups
from ...domain.judge import GOAL_LABEL, STATUS_LABEL
from ..conditions import FIELD_LABEL
from ..llm import LLMError, chat_text
from ..memory import summarize_candidate
from ..prompts import RESPOND_CHAT_SYSTEM, RESPOND_FACT_SYSTEM, RESPOND_PLAN_SYSTEM
from .common import min_observe_default, traced

SAFETY = "야간 산간 이동은 결빙·야생동물에 주의하세요."

# 후속 질문은 응답 문장과 동시에 만든다 (기다리는 시간을 늘리지 않음)
_POOL = ThreadPoolExecutor(max_workers=4, thread_name_prefix="follow")


def _start_follow(state: dict, payload: dict | None, em):
    return _POOL.submit(llm_follow_ups, state, payload, em)


def _collect(fut) -> list[str] | None:
    try:
        return fut.result(timeout=20)
    except Exception:  # noqa: BLE001 - 후속 질문 실패는 응답과 무관 (규칙 제안으로 대신)
        return None

MISSING_TEXT = {
    "origin": "출발지 (귀가·출발 시각에 맞춰 이동 시간을 계산하려면 필요해요)",
    "origin_or_site": "출발지나 가고 싶은 관측지·지역 (관측지를 찾을 기준이 필요해요)",
    "nights": "관측할 날짜 (예: '이번 주 금요일 밤')",
    "location": "어느 지역 기준인지 (예: '서울', '양평')",
    "candidates": "저장할 후보 (먼저 관측 계획을 요청해 주세요)",
    "save_choice": "저장할 후보 번호 (예: '1번 저장해줘')",
    "site_not_found": "말씀하신 관측지를 찾지 못했어요. 관측지 이름을 다시 확인해 주세요",
    "worker_failed": "필요한 정보를 조회하지 못했어요. 조건을 조금 바꿔서 다시 말해 주세요",
    "plan_for_calendar": "캘린더에 등록할 계획 (먼저 계획을 저장하거나 '3번 계획 등록해줘'처럼 번호를 알려 주세요)",
}


def _fatal_text(f: dict) -> str:
    code = f.get("code")
    if code == "NO_API_KEY":
        return ("필요한 API 키가 설정되지 않아 요청을 처리할 수 없어요. 서버의 `.env` 파일에 "
                + ", ".join(f"`{k}`({v})" for k, v in API_KEY_NAMES.items()) + " 값이 있는지 확인해 주세요.")
    if code == "AUTH_ERROR":
        return "외부 API 인증에 실패했어요. API 키가 올바른지(공공데이터포털은 승인 직후 잠시 걸릴 수 있음) 확인해 주세요."
    if code == "RATE_LIMIT":
        return "외부 API 호출 한도를 넘었어요. 잠시 후 다시 시도해 주세요."
    return "요청을 처리하는 중 문제가 생겼어요. 잠시 후 다시 시도해 주세요."


SOURCE_BY_TOOL = {
    "get_dark_windows": "한국천문연구원 출몰시각",
    "get_astro_events": "한국천문연구원 천문현상",
    "get_sky_forecast": "기상청 단기예보",
    "search_observation_sites": "카카오 로컬",
    "get_drive_time": "카카오모빌리티",
    "search_astro_guide": "한국어 위키백과(지식 문서)",
    "get_schedule": "내 일정(캘린더)",
    "get_sky_targets": "천체 위치 계산(PyEphem)",
}


def targets_brief(targets: list[dict] | None, n: int = 5) -> list[dict] | None:
    if not targets:
        return None
    return [{"name": t["name"], "how": t["how"], "best_at": t["best_at"][11:16], "dir": t["dir"], "alt": t["alt"]}
            for t in targets[:n]]
MIN_GUIDE_SCORE = 0.4


def _guide_payload(g: dict | None) -> dict | None:
    if not g:
        return None
    if not g.get("ok"):
        return {"error": g.get("error")}
    hits = g["data"]["hits"]
    kept = [h for i, h in enumerate(hits) if i == 0 or h["score"] >= MIN_GUIDE_SCORE]   # 관련도 낮은 문단은 근거에서 제외
    return {"hits": [{"title": h["title"], "url": h["url"], "text": h["text"][:900], "score": h["score"]} for h in kept],
            "source": (g.get("meta") or {}).get("source")}


def criteria(state: dict) -> list[str]:
    cond, ex = state["conditions"], state.get("exec", {})
    min_obs = cond.get("min_observe_min") or min_observe_default()
    out = [
        f"최소 관측 시간: 연속 {min_obs}분 이상" + ("" if cond.get("min_observe_min") else " (기본값)"),
        "어두운 시간: 저녁 천문박명 종료 ~ 다음날 아침 천문박명 시작 (한국천문연구원 출몰시각)",
        "하늘: 맑음 = 충족, 구름많음 = 부분 충족, 흐림·비 = 불가 (기상청 단기예보, 오늘~약 4일 뒤까지만)",
    ]
    if ex.get("moon_policy", "avoid") == "avoid" or state.get("replan_history"):
        out.append("달: 달이 떠 있는 시간은 제외 (은하수·유성우·별 관측 기준)")
    if cond.get("return_by"):
        out.append(f"귀가 {cond['return_by']}: 철수 시각에 출발하는 기준의 실제 이동 시간(카카오모빌리티)으로 철수 시한 계산")
    if cond.get("stay_until"):
        out.append(f"관측지 체류 한계: {cond['stay_until']}")
    if any(p["tool"] == "get_schedule" for p in state.get("plan", [])):
        out.append("내 일정: 그 밤의 다른 일정 시간(이동 시간을 알면 앞뒤 이동 시간 포함)은 관측 가능 시간에서 제외")
    out.extend(ex.get("criteria", []))
    return out


def plan_payload(state: dict) -> tuple[dict, list[dict]]:
    cands = state.get("candidates", [])
    rec = [c for c in cands if c["status"] != "fail"][:3]
    rec_keys = {(c["site"]["site_id"], c["night"]) for c in rec}
    # 추천된 관측지·밤을 원래 목표로 판단해 불충족이었던 기록은 '제외 후보'가 아니라 '원래 목표 결과'로 따로 요약
    exc = [c for c in cands if c["status"] == "fail" and (c["site"]["site_id"], c["night"]) not in rec_keys]
    lowered = [c for c in cands if c["status"] == "fail" and (c["site"]["site_id"], c["night"]) in rec_keys]
    original_goal = None
    if any(h["strategy"] == "lower_goal" for h in state.get("replan_history", [])):
        reasons = list(dict.fromkeys(r for c in lowered for r in c["reasons"]))[:3]
        original_goal = {"goal": cands and next((c["goal_label"] for c in lowered), None),
                         "result": "불충족", "reasons": reasons,
                         "note": "그래서 목표를 '달빛 무관 관측(달·밝은 별)'으로 낮춰 다시 판단한 결과가 recommended 임"}
    rec_out = []
    for i, c in enumerate(rec, 1):
        rec_out.append({
            "no": i, "site": c["site"]["name"], "address": c["site"].get("address"), "url": c["site"].get("url"),
            "distance_km": c["site"].get("distance_km"), "night": c["night"], "observe": c["observe"],
            "observe_minutes": c["observe_minutes"], "status_label": c["status_label"], "goal": c["goal_label"],
            "dark": c["dark"], "moon_up": c["moon_up"], "weather": c["weather"].get("summary"),
            "leave_by": c["leave_by"], "travel": c["travel"], "reasons": c["reasons"], "notes": c["notes"],
            "other_schedules_that_night": c.get("busy"),
            "targets": targets_brief(c.get("targets")),
        })
        if c.get("requested"):           # 사용자가 천체를 콕 집어 말한 경우에만 키를 넣는다 (없으면 LLM 이 그 줄을 쓰지 않게)
            rec_out[-1]["requested"] = [{"name": q["name"], "in_window": q["in_window"],
                                         **({"best_at": q["best_at"][11:16], "dir": q["dir"], "alt": q["alt"]} if q.get("best_at") else {"not_up": True})}
                                        for q in c["requested"]]
    payload = {
        "conditions": {FIELD_LABEL.get(k, k): (GOAL_LABEL.get(v, v) if k == "goal" else v)
                       for k, v in state["conditions"].items()},
        "recommended": rec_out,
        "original_goal": original_goal,
        "excluded": [{"site": c["site"]["name"], "night": c["night"], "goal": c["goal_label"], "reasons": c["reasons"]}
                     for c in exc[:6]],
        "excluded_count": len(exc),
        "criteria": criteria(state),
        "replans": state.get("replan_history", []),
        "stop_reason": state.get("stop_reason"),
        "tool_failures": [f'{e.get("tool") or e.get("step")}: {e.get("message")}' for e in state.get("errors", [])][:5],
        "notes": state.get("notes", []),
    }
    return payload, [summarize_candidate(i, c) for i, c in enumerate(rec, 1)]


def _plan_template(p: dict) -> str:
    lines = []
    if p.get("original_goal"):
        og = p["original_goal"]
        lines.append(f"원래 목표({og['goal']})로는 조건을 만족하는 시간이 없었어요: {'; '.join(og['reasons'])}")
        lines.append("그래서 달빛과 무관한 관측(달·밝은 별)으로 목표를 낮춰 다시 찾았어요.\n")
    if p["recommended"]:
        lines.append(f"조건에 맞는 관측 후보 {len(p['recommended'])}곳을 찾았어요.")
        for r in p["recommended"]:
            obs = f'{r["observe"][0][5:16].replace("T", " ")} ~ {r["observe"][1][11:16]}' if r["observe"] else "-"
            lines.append(f'**{r["no"]}. {r["site"]}** — {r["night"]} 밤, {obs} ({r["observe_minutes"]}분, {r["status_label"]})')
            if r["weather"]:
                lines.append(f'   하늘: {r["weather"]}')
            if r["leave_by"]:
                lines.append(f'   철수 시한: {r["leave_by"][11:16]}')
            if r.get("targets"):
                lines.append("   볼거리: " + ", ".join(f'{t["name"]}({t["dir"]} {t["best_at"]})' for t in r["targets"][:3]))
            for q in r.get("requested") or []:
                lines.append(f'   {q["name"]}: ' + (f'{q["best_at"]} {q["dir"]} {q["alt"]}°에서 보여요' if q["in_window"]
                             else "그 밤에는 뜨지 않아요" if q.get("not_up")
                             else f'관측 시간에는 낮아요 — {q["best_at"]}쯤 {q["dir"]} {q["alt"]}°로 가장 높아요'))
    else:
        lines.append("조건을 모두 만족하는 관측 후보를 찾지 못했어요.")
    if p["excluded"]:
        lines.append("\n제외한 후보:")
        lines.extend(f'- {e["site"]} {e["night"]}: {"; ".join(e["reasons"])}' for e in p["excluded"][:4])
    lines.append("\n판단 기준:")
    lines.extend(f"- {c}" for c in p["criteria"])
    if p["recommended"]:
        lines.append('\n저장하려면 "1번 저장해줘"처럼 말해 주세요.')
    return "\n".join(lines)


@traced("respond")
def respond(state: dict, config, em) -> dict:
    intent = state.get("intent")
    if state.get("fatal"):
        return {"status": "error", "reply": _fatal_text(state["fatal"])}

    if state.get("missing"):
        items = [MISSING_TEXT.get(m, m) for m in state["missing"]]
        known = {FIELD_LABEL.get(k, k): (GOAL_LABEL.get(v, v) if k == "goal" else v)
                 for k, v in (state.get("conditions") or {}).items() if v}
        text = "계획을 세우려면 다음 정보가 더 필요해요:\n" + "\n".join(f"- {i}" for i in items)
        if known and intent == "PLAN":
            text += "\n\n지금까지 받은 조건: " + ", ".join(f"{k} {v}" for k, v in known.items())
        return {"status": "asked", "reply": text}

    if intent == "SAVE":
        p, overlaps = state.get("saved_plan"), state.get("overlaps", [])
        if not p:
            return {"status": "error", "reply": "계획을 저장하지 못했어요."}
        text = (f"관측 계획을 저장했어요 (#{p['id']}): **{p['site_name']}**, {p['night_date']} 밤 "
                f"{p['observe_start'][11:16]} ~ {p['observe_end'][11:16]}.")
        if overlaps:
            text += "\n\n⚠ 같은 날짜에 시간이 겹치는 계획이 있어요: " + ", ".join(f"#{o['id']} {o['title']}" for o in overlaps)
        text += "\n계획 관리 화면에서 수정·삭제할 수 있어요."
        return {"status": "saved", "reply": text}

    if intent == "CALENDAR":
        r = state.get("calendar_result") or {}
        if r.get("ok"):
            ev = r["data"]["event"]
            text = (f"계획 #{r['data']['plan_id']}을(를) 캘린더({r['meta'].get('provider')})에 등록했어요: "
                    f"**{ev['title']}** {ev['start'].replace('T', ' ')} ~ {ev['end'][11:16]}")
            if r["meta"].get("note"):
                text += f"\n({r['meta']['note']})"
            if ev.get("link"):
                text += f"\n{ev['link']}"
            return {"status": "saved", "reply": text}
        err = r.get("error") or {}
        return {"status": "error", "reply": f"캘린더에 등록하지 못했어요: {err.get('message', '알 수 없는 오류')}"}

    if intent == "CHAT":
        fut = _start_follow(state, None, em)
        try:
            reply = chat_text(RESPOND_CHAT_SYSTEM, state["message"], em, "respond", "chat", stream=True)
        except LLMError:
            reply = "안녕하세요! 날짜·출발지·귀가 시각을 알려 주시면 별 보기 좋은 관측 계획을 찾아 드려요."
        return {"status": "chat", "reply": reply, "suggestions": _collect(fut)}

    if intent == "FACT":
        data = {"sites": [{"place": r["site"]["name"],
                           "nights": [{k: n[k] for k in ("date", "dark_start", "dark_end", "moon_up", "windows", "sun_moon")}
                                      for n in r["nights"]],
                           "targets": {d: [{k: t.get(k) for k in ("name", "kind", "how", "best_at", "alt", "dir", "visible", "note")}
                                           for t in v["targets"]] for d, v in (r.get("targets") or {}).items()} or None,
                           "forecast": {d: (f["data"]["hours"] if f.get("ok") else f.get("error"))
                                        for d, f in r["forecast"].items()}}
                          for r in state.get("site_runs", [])],
                "events": state.get("extra", {}).get("events"),
                "guide": _guide_payload(state.get("extra", {}).get("guide")),
                "schedule": state.get("extra", {}).get("schedule"),
                "errors": state.get("errors", []),
                "source": ", ".join(SOURCE_BY_TOOL[p["tool"]] for p in state.get("plan", []) if p["tool"] in SOURCE_BY_TOOL)}
        guide = data["guide"]
        if guide and guide.get("error", {}).get("code") == "NO_INDEX" and not data["sites"] and not data["events"]:
            return {"status": "answered", "reply": "그 질문에 답할 관측 지식 자료를 아직 모으지 못했어요. "
                    "(지식 문서 색인이 없음 — 관리자가 `scripts/build_rag_index.py` 로 색인을 만들어야 해요)"}
        fut = _start_follow(state, None, em)
        try:
            reply = chat_text(RESPOND_FACT_SYSTEM, f"[질문]\n{state['message']}\n\n[Tool 결과 JSON]\n"
                              + json.dumps(data, ensure_ascii=False)[:14000], em, "respond", "fact_answer", stream=True)
        except LLMError:
            reply = "조회 결과:\n```json\n" + json.dumps(data, ensure_ascii=False, indent=1)[:2000] + "\n```"
        if guide and guide.get("hits"):
            # 근거 문서와 출처는 LLM 에 맡기지 않고 항상 붙인다
            refs = list(dict.fromkeys((h["title"], h["url"]) for h in guide["hits"]))
            reply += "\n\n근거 문서 (" + (guide.get("source") or "") + "):\n" + "\n".join(f"- {t}: {u}" for t, u in refs)
        return {"status": "answered", "reply": reply, "suggestions": _collect(fut)}

    # PLAN
    payload, mem_cands = plan_payload(state)
    cands = state.get("candidates", [])
    if any(c["status"] == "ok" for c in cands):
        status = "answered"
    elif payload["recommended"]:
        status = "partial"
    elif state.get("stop_reason") == "limit":
        status = "limit_reached"
    else:
        status = "exhausted"
    fut = _start_follow(state, payload, em)
    try:
        reply = chat_text(RESPOND_PLAN_SYSTEM, "[계산 결과 JSON]\n" + json.dumps(payload, ensure_ascii=False),
                          em, "respond", "plan_answer", stream=True)
        # 계산 결과와 어긋난 응답 차단: 추천 후보 이름이 빠졌으면 LLM 응답을 버리고 템플릿 사용
        missing_sites = [r["site"] for r in payload["recommended"] if r["site"] not in reply]
        if missing_sites:
            em.emit("llm_output_rejected", "respond", reason="추천 후보가 응답에 없음", missing=missing_sites)
            reply = _plan_template(payload)
    except LLMError:
        reply = _plan_template(payload)
    reply = reply.rstrip() + f"\n\n_{SAFETY}_"
    return {"status": status, "reply": reply, "memory_candidates": mem_cands, "payload": payload,
            "suggestions": _collect(fut)}


@traced("save")
def save(state: dict, config, em) -> dict:
    """계획 저장은 사용자가 이미 정한 값을 다루는 작업이라 Tool 이 아니라 실행 흐름이 직접 한다."""
    from ...storage import plans
    from datetime import timedelta
    from ...domain import timeline as tl

    mem = state["memory"]
    choice = state.get("save_choice")
    cands = mem.get("last_candidates", [])
    if not choice or not (1 <= choice <= len(cands)):
        return {"missing": ["save_choice"]}
    c = cands[choice - 1]
    obs_s, obs_e = tl.parse_dt(c["observe"][0]), tl.parse_dt(c["observe"][1])
    travel = c.get("travel") or {}
    data = {
        "title": f'{c["site"]["name"]} {c["night"]} 관측',
        "site_name": c["site"]["name"], "site_address": c["site"].get("address"),
        "site_lat": c["site"].get("lat"), "site_lon": c["site"].get("lon"), "site_url": c["site"].get("url"),
        "night_date": c["night"],
        "observe_start": c["observe"][0], "observe_end": c["observe"][1],
        "depart_at": travel.get("depart_by") or (tl.fmt(obs_s - timedelta(minutes=travel["go_min"])) if travel.get("go_min") else None),
        # 귀가편을 조회하지 않았으면(귀가 제약 없음) 가는 길 이동 시간으로 귀가 시각을 어림한다 (basis.return_estimated)
        "return_at": tl.fmt(obs_e + timedelta(minutes=travel.get("back_min") or travel.get("go_min")))
        if (travel.get("back_min") or travel.get("go_min")) else None,
        "goal": c.get("goal"), "status": c["status"],
        "basis": {"dark": c.get("dark"), "moon_up": c.get("moon_up"), "weather": c.get("weather_summary"),
                  "weather_hours": c.get("weather_hours"), "targets": c.get("targets"), "origin": c.get("origin"),
                  "travel": travel, "leave_by": c.get("leave_by"), "candidate_id": c["candidate_id"],
                  "return_estimated": not travel.get("back_min") and bool(travel.get("go_min")),
                  "sources": ["한국천문연구원 출몰시각", "기상청 단기예보", "카카오 로컬", "카카오모빌리티", "천체 위치 계산(PyEphem)"]},
    }
    plan, overlaps = plans.create(data)
    em.emit("plan_saved", "save", plan_id=plan["id"], candidate_no=choice, overlaps=overlaps)
    return {"saved_plan": plan, "overlaps": overlaps}


def route_after_save(state: dict) -> str:
    return "respond"


_ = STATUS_LABEL
