"""대화 뒤에 붙는 후속 질문 제안.

- 관측 계획·사실 조회·일반 대화: LLM 이 방금 결과(관측지·날짜·행성·불충족 이유)를 보고 이어 물을 만한 요청을 쓴다.
  응답 문장 생성과 동시에(병렬) 돌려 기다리는 시간을 늘리지 않는다. 규칙으로 길이·중복·처리 가능 여부를 거른다.
- 저장·캘린더 등록·되묻기: 다음 행동이 정해져 있어 규칙으로 만든다. LLM 이 실패해도 규칙 제안으로 대신한다.
"""
from __future__ import annotations

import json
import re

from ..calendar_sync.providers import enabled as calendar_enabled
from .llm import LLMError, chat_json

FOLLOW_SYSTEM = """너는 천체 관측 플래너 '별마중'의 후속 질문 추천기다. 사용자가 방금 받은 결과를 보고, 사용자가 바로 이어서 보낼 만한 요청 3개를 만든다.

규칙
- 사용자가 직접 입력하는 말투의 짧은 한국어 요청문 (20자 안팎, 최대 35자). 예: "토성 고리는 몇 배율이면 보여?", "토요일 밤으로 다시 찾아줘"
- 이 서비스가 처리할 수 있는 것만: 조건을 바꿔 다시 찾기(날짜·귀가 시각·출발지·관측지·지역·목표), 특정 장소·날짜의 달·날씨·볼거리 조회,
  천체·관측 지식 질문(망원경, 행성, 성단, 관측 요령, 광공해 등). 저장 요청은 만들지 않는다(화면이 따로 붙인다).
- 결과의 구체적인 내용(관측지 이름, 날짜, 행성·성단 이름, 불충족 이유, 재계획 내용)을 활용해 그 대화에만 맞는 질문을 쓴다.
- 결과에 이미 나온 정보를 그대로 다시 묻지 않는다. 세 질문은 서로 다른 방향(조건 바꾸기 / 관측 지식 / 다른 날·장소 등)으로.
JSON 으로만 답한다: {"questions": ["...", "...", "..."]}"""


def _context(state: dict, payload: dict | None) -> str:
    intent = state.get("intent")
    ctx: dict = {"user_message": state.get("message"), "intent": intent}
    if intent == "PLAN" and payload:
        ctx["recommended"] = [{"no": r["no"], "site": r["site"], "night": r["night"], "observe": r["observe"],
                               "status": r["status_label"], "goal": r["goal"],
                               "targets": [t["name"] for t in (r.get("targets") or [])[:4]]}
                              for r in payload.get("recommended", [])]
        ctx["original_goal"] = payload.get("original_goal")
        ctx["replans"] = [h.get("strategy_label") for h in payload.get("replans", [])]
        ctx["excluded_reasons"] = list(dict.fromkeys(r for e in payload.get("excluded", []) for r in e["reasons"]))[:3]
        ctx["conditions"] = payload.get("conditions")
    elif intent == "FACT":
        ctx["tools_used"] = [p["tool"] for p in state.get("plan", [])]
        ctx["places"] = [r["site"]["name"] for r in state.get("site_runs", [])]
        ctx["targets"] = sorted({t["name"] for r in state.get("site_runs", []) for v in (r.get("targets") or {}).values()
                                 for t in v["targets"][:5]})
        guide = (state.get("extra") or {}).get("guide") or {}
        ctx["guide_titles"] = [h["title"] for h in ((guide.get("data") or {}).get("hits") or [])][:3]
    return json.dumps(ctx, ensure_ascii=False, default=str)[:3500]


def _clean(items, user_message: str) -> list[str]:
    out = []
    for q in items or []:
        if not isinstance(q, str):
            continue
        q = re.sub(r"\s+", " ", q).strip().strip('"')
        if not (4 <= len(q) <= 40) or q == user_message.strip() or "저장" in q:
            continue
        if q not in out:
            out.append(q)
    return out[:3]


def llm_follow_ups(state: dict, payload: dict | None, em) -> list[str] | None:
    """LLM 후속 질문. 실패하거나 쓸 만한 게 2개 미만이면 None (규칙 제안으로 대신)."""
    try:
        out = chat_json(FOLLOW_SYSTEM, _context(state, payload), em, "respond", "follow_up")
    except LLMError:
        return None
    qs = _clean(out.get("questions"), state.get("message") or "")
    return qs if len(qs) >= 2 else None

STARTERS = [
    "오늘 밤 서울에서 볼 수 있는 별자리 알려줘",
    "이번 주말 밤에 별 보러 가고 싶어. 서울 출발, 새벽 2시 전 귀가",
    "12월 쌍둥이자리 유성우 언제야?",
]


def _md(d: str) -> str:
    return f"{int(d[5:7])}월 {int(d[8:10])}일"


def follow_ups(final: dict) -> list[str]:
    intent, status = final.get("intent"), final.get("status")
    if status == "error" or final.get("fatal"):
        return []
    llm_qs = final.get("suggestions")
    if llm_qs and not final.get("missing"):
        recs = final.get("memory_candidates") or []
        return (["1번 저장해줘"] if intent == "PLAN" and recs else []) + llm_qs[:3 if intent != "PLAN" or not recs else 2]
    missing = final.get("missing") or []
    if missing:
        m = missing[0]
        return {
            "origin": ["서울 출발이야", "수원 출발이야"],
            "origin_or_site": ["서울 출발이야", "별마로천문대로 가고 싶어"],
            "nights": ["오늘 밤", "이번 주 토요일 밤"],
            "location": ["서울 기준이야"],
            "save_choice": ["1번 저장해줘"],
            "candidates": STARTERS[1:2],
            "plan_for_calendar": ["1번 저장해줘"],
        }.get(m, [])

    cond = final.get("conditions") or {}
    if intent == "PLAN":
        recs = final.get("memory_candidates") or []
        if recs:
            r1 = recs[0]
            out = ["1번 저장해줘", f"{_md(r1['night'])} 밤 {r1['site']['name']}에서 볼 수 있는 별자리 알려줘"]
            if not cond.get("site_name"):
                out.append("다른 관측지도 찾아줘")
            return out
        out = ["다음 주말로 다시 찾아줘"]
        if cond.get("return_by"):
            out.append("귀가를 새벽 4시로 늦추면 어때?")
        out.append("달이 떠 있어도 괜찮아")
        return out

    if intent == "SAVE" and final.get("saved_plan"):
        out = []
        if calendar_enabled():
            out.append("방금 저장한 계획 캘린더에 등록해줘")
        n = len((final.get("memory") or {}).get("last_candidates") or [])
        choice = final.get("save_choice") or 1
        if n > 1:
            out.append(f"{2 if choice == 1 else 1}번도 저장해줘")
        out.append("다른 날짜도 찾아줘")
        return out

    if intent == "CALENDAR":
        return ["다른 날짜도 찾아줘", "관측할 때 준비물은 뭐가 필요해?"]

    if intent == "FACT":
        asked_targets = any(p["tool"] == "get_sky_targets" for p in final.get("plan") or [])
        out = ["오늘 밤 서울 출발로 별 보러 갈 곳 찾아줘"]
        out.append("광공해가 뭐야?" if asked_targets else "오늘 밤 서울에서 볼 수 있는 별자리 알려줘")
        return out

    return STARTERS
