"""대화 뒤에 붙는 후속 질문 제안 (규칙, LLM 없음).

결과 상태에 맞춰 바로 이어서 보낼 만한 요청 2~3개를 만든다. 화면에서는 눌러서 보내는 말풍선으로 보인다.
모두 이 Agent 가 처리할 수 있는 요청만 제안한다 (저장·캘린더 등록·볼거리 조회·조건 바꿔 다시 찾기).
"""
from __future__ import annotations

from ..calendar_sync.providers import enabled as calendar_enabled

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
