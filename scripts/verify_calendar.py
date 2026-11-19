"""명세 4.6 F3023 확인 — 캘린더 연동 Tool.

실행: python scripts/verify_calendar.py
결과: docs/verification/calendar_check_<시각>.json   (검증용 별도 DB: data/verify_cal.db)
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DB_PATH"] = str(ROOT / "data" / "verify_cal.db")
os.environ["CALENDAR_PROVIDER"] = "local"
os.environ["GOOGLE_TOKEN"] = str(ROOT / "data" / "no_such_token.json")
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")
Path(os.environ["DB_PATH"]).unlink(missing_ok=True)

from app.agent.graph import run_turn  # noqa: E402
from app.calendar_sync import providers  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.tools import registry  # noqa: E402

results = []


def check(name, passed, note="", data=None):
    results.append({"check": name, "pass": bool(passed), "note": note, "data": data})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<54} {note}")


class FakeGoogle:
    """googleapiclient 의 events() 체인을 흉내 내는 가짜 서비스 (Google 응답 형식 그대로)."""
    def __init__(self):
        self.items = []

    def events(self):
        return self

    def list(self, **kw):
        self._last = ("list", kw)
        return self

    def insert(self, calendarId, body):
        item = {**body, "id": f"g{len(self.items) + 1}", "htmlLink": "https://calendar.google.com/event?eid=fake",
                "start": {"dateTime": body["start"]["dateTime"]}, "end": {"dateTime": body["end"]["dateTime"]}}
        self.items.append(item)
        self._last = ("insert", item)
        return self

    def execute(self):
        kind, v = self._last
        if kind == "insert":
            return v
        lo, hi = v["timeMin"][:16], v["timeMax"][:16]
        return {"items": [i for i in self.items if i["start"]["dateTime"][:16] < hi and i["end"]["dateTime"][:16] > lo]}


def main() -> int:
    today = now_kst().date()
    d0 = today.isoformat()
    d1 = (today + timedelta(days=1)).isoformat()

    # 1) 입출력 형식
    spec = {t["name"]: t for t in registry.describe()}
    check("일정 조회·등록 Tool 정의 (로컬 서버 API 툴)",
          spec["get_schedule"]["kind"] == "local" and spec["register_calendar"]["kind"] == "local")
    check("등록 Tool 입력은 계획 식별자 하나뿐", list(spec["register_calendar"]["inputs"]) == ["plan_id"],
          str(list(spec["register_calendar"]["inputs"])))

    # 2) 로컬 구현체 동작
    local = providers.LocalCalendar()
    local.create_event("야간 회의", f"{d1}T01:00", f"{d1}T03:30")
    r = registry.call("get_schedule", {"date": d0})
    check("로컬: 그 밤 일정 조회", r["ok"] and [e["title"] for e in r["data"]["events"]] == ["야간 회의"],
          f"provider={r['meta'].get('provider')} window={r['data']['window'] if r['ok'] else ''}")
    local_keys = sorted(r["data"]["events"][0].keys())

    # 3) 조회한 일정을 제약 판단에 반영
    res = run_turn(None, "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어")
    cands = res["candidates"]
    reasons = [x for c in cands for x in c["reasons"]]
    used = [p["tool"] for p in res["plan"]]
    check("관측 계획에 get_schedule 포함 (규칙)", "get_schedule" in used, str(used))
    check("일정 때문에 관측 시간 부족 → 사유에 일정 표시", any("야간 회의" in x for x in reasons),
          f"status={res['status']} reasons={reasons[:1]}", {"reply": res["reply"]})

    # 4) 저장 후 캘린더 등록 (대화)
    sid = None
    res = run_turn(sid, "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해")
    sid = res["session_id"]
    res = run_turn(sid, "1번 저장해줘")
    plan = res["saved_plan"]
    res = run_turn(sid, "방금 저장한 계획 캘린더에 등록해줘")
    calls = [e["payload"] for e in res["trace"] if e["type"] == "tool_call" and e["payload"]["tool"] == "register_calendar"]
    ev = next((e["payload"]["data"]["event"] for e in res["trace"]
               if e["type"] == "tool_result" and e["payload"]["tool"] == "register_calendar" and e["payload"]["ok"]), None)
    check("대화로 캘린더 등록: Tool 에 plan_id 만 전달", calls and calls[0]["args"] == {"plan_id": plan["id"]},
          json.dumps(calls[0]["args"] if calls else None))
    check("등록 일정의 제목·시각은 저장소 값 그대로",
          ev and plan["title"] in ev["title"] and ev["start"] == (plan["depart_at"] or plan["observe_start"])
          and ev["end"] == (plan["return_at"] or plan["observe_end"]),
          f"{ev['title'] if ev else '-'} {ev['start'] if ev else ''}~{ev['end'] if ev else ''}")
    again = registry.call("register_calendar", {"plan_id": plan["id"]})
    check("같은 계획 재등록 → 기존 일정 반환 (중복 방지)", again["ok"] and again["data"]["event"].get("already_registered"))
    miss = registry.call("register_calendar", {"plan_id": 99999})
    check("없는 계획 → NO_RESULT", not miss["ok"] and miss["error"]["code"] == "NO_RESULT")

    # 5) 구현체를 Google 로 교체해도 입출력 형식 동일
    os.environ["CALENDAR_PROVIDER"] = "google"
    r = registry.call("get_schedule", {"date": d0})
    check("Google 미연결 → NO_CALENDAR_AUTH (같은 실패 형식)", not r["ok"] and r["error"]["code"] == "NO_CALENDAR_AUTH",
          r.get("error", {}).get("message", ""))
    fake = FakeGoogle()
    providers.set_provider(providers.GoogleCalendar(service=fake))
    reg = registry.call("register_calendar", {"plan_id": plan["id"]})
    got = registry.call("get_schedule", {"date": plan["night_date"]})
    g_keys = sorted(got["data"]["events"][0].keys()) if got["ok"] and got["data"]["events"] else []
    check("Google 구현체: 등록 → 조회 동작", reg["ok"] and got["ok"] and got["meta"]["provider"] == "google",
          f"{reg['data']['event']['title'] if reg['ok'] else reg.get('error')}")
    check("Google 구현체: Tool 출력 형식이 로컬과 동일", g_keys == local_keys and sorted(reg["data"].keys()) == ["event", "plan_id"],
          f"local={local_keys} google={g_keys}")
    providers.set_provider(None)
    os.environ["CALENDAR_PROVIDER"] = "local"

    out = ROOT / "docs" / "verification" / f"calendar_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    passed = sum(x["pass"] for x in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
