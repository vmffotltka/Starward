"""F3023 실계정 확인 — Google Calendar 구현체로 조회·제약 반영·등록.

준비: scripts/google_auth.py 로 data/google_token.json 생성
실행: python scripts/verify_calendar_google.py [plan_id]
결과: docs/verification/calendar_google_check_<시각>.json
※ 실제 캘린더에 테스트 일정을 만들었다가 지운다. 계획 등록 일정은 남긴다.
"""
from __future__ import annotations

import json
import os
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["CALENDAR_PROVIDER"] = "google"
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.agent.graph import run_turn  # noqa: E402
from app.calendar_sync.providers import GoogleCalendar, get_provider  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.storage import plans  # noqa: E402
from app.tools import registry  # noqa: E402

results = []


def check(name, passed, note="", data=None):
    results.append({"check": name, "pass": bool(passed), "note": note, "data": data})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<50} {note}")


def main() -> int:
    plan_id = int(sys.argv[1]) if len(sys.argv) > 1 else None
    g = get_provider()
    check("구현체가 Google Calendar", isinstance(g, GoogleCalendar), type(g).__name__)

    today = now_kst().date()
    tomorrow = today + timedelta(days=1)
    test = g.create_event("야간 회의 (플래너 테스트)", f"{tomorrow}T01:00", f"{tomorrow}T03:30",
                          description="천체 관측 플래너 F3023 검증용 — 자동 삭제")
    check("테스트 일정 생성 (Google)", bool(test.get("id")), f"{test['start']} ~ {test['end'][11:]}")
    try:
        r = registry.call("get_schedule", {"date": today.isoformat()})
        titles = [e["title"] for e in r["data"]["events"]] if r["ok"] else []
        check("get_schedule 이 Google 일정을 같은 형식으로 반환", r["ok"] and r["meta"]["provider"] == "google"
              and "야간 회의 (플래너 테스트)" in titles, f"{titles}")

        res = run_turn(None, "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어")
        reasons = [x for c in res["candidates"] for x in c["reasons"]]
        check("Google 일정이 관측 계획 제약 판단에 반영", any("야간 회의" in x for x in reasons),
              f"status={res['status']} {reasons[:1]}", {"reply": res["reply"], "reasons": reasons})
    finally:
        g.delete_event(test["id"])
        left = [e for e in g.list_events(now_kst().replace(hour=0, minute=0), now_kst() + timedelta(days=3))
                if e["id"] == test["id"]]
        check("테스트 일정 삭제", not left)

    if plan_id is None:
        ps = plans.list_plans()
        plan_id = ps[-1]["id"] if ps else None
    if plan_id:
        p = plans.get(plan_id)
        reg = registry.call("register_calendar", {"plan_id": plan_id})
        ev = reg["data"]["event"] if reg["ok"] else {}
        check("register_calendar(plan_id) → Google 일정 등록", reg["ok"] and reg["meta"]["provider"] == "google",
              f"#{plan_id} {ev.get('title')} {ev.get('link', '')[:40]}…")
        check("등록 일정 제목·시각 = 저장소 값",
              p["title"] in ev.get("title", "") and ev.get("start") == (p["depart_at"] or p["observe_start"])
              and ev.get("end") == (p["return_at"] or p["observe_end"]), f"{ev.get('start')} ~ {ev.get('end')}")

    out = ROOT / "docs" / "verification" / f"calendar_google_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    passed = sum(x["pass"] for x in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
