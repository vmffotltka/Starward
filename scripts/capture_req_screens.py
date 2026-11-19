"""요구사항별 증빙 화면 (docs/screenshots/req/). README '요구사항별 구현' 에 쓴다.

준비: 백엔드 8000(단일 구조), 정적 서버 5500. F3021 화면은 Planner·Worker 백엔드를 8001 에 띄워야 찍힌다.
    $env:AGENT_MODE='planner_worker'; python -m uvicorn app.main:app --app-dir backend --port 8001
실제 요청을 보내 찍는다 (LLM·외부 API 호출 약 10건). 증빙용으로 만든 계획·캘린더 일정은 찍은 뒤 지운다.

    python scripts/capture_req_screens.py            # 전부
    python scripts/capture_req_screens.py plans rag  # 일부
"""
from __future__ import annotations

import asyncio
import base64
import json
import sys
import urllib.request
from pathlib import Path
from urllib.parse import quote

sys.path.insert(0, str(Path(__file__).resolve().parent))
import capture_screens as cs  # noqa: E402

OUT = cs.ROOT / "docs" / "screenshots" / "req"
API = "http://localhost:8000"


def http(method: str, path: str, body: dict | None = None, base: str = API):
    req = urllib.request.Request(base + path, method=method, data=json.dumps(body).encode() if body else None,
                                 headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read() or b"null")


async def shot(p: cs.Page, name: str, selector: str | None = None, pad: int = 8, settle: float = 1.0):
    """selector 가 있으면 그 요소만 잘라서, 없으면 화면 전체."""
    await p.js("document.fonts && document.fonts.ready.then(() => true)")
    await asyncio.sleep(settle)
    params = {"format": "png"}
    if selector:
        r = await p.js(f"(() => {{ const e = document.querySelector({json.dumps(selector)}); if (!e) return null;"
                       " const b = e.getBoundingClientRect(); return [b.left, b.top, b.width, b.height]; })()")
        if not r:
            print(f"  ! 요소 없음: {selector}")
            return
        x, y, w, h = r
        params["clip"] = {"x": max(0, x - pad), "y": max(0, y - pad), "width": w + pad * 2, "height": h + pad * 2, "scale": 1}
    res = await p.call("Page.captureScreenshot", **params)
    (OUT / name).write_bytes(base64.b64decode(res["data"]))
    print(f"  saved req/{name}")


async def viewport(p, w=1440, h=900):
    await p.call("Emulation.setDeviceMetricsOverride", width=w, height=h, deviceScaleFactor=1, mobile=False)


async def chat_new(p, q: str, api_base: str | None = None, wait_done: bool = True):
    await p.goto(f"{cs.WEB}/chat.html")
    await p.js("localStorage.removeItem('sessionId'); localStorage.setItem('sideTab', 'conv'); true")
    await p.js(f"localStorage.setItem('apiBase', {json.dumps(api_base)}); true" if api_base else "localStorage.removeItem('apiBase'); true")
    await p.goto(f"{cs.WEB}/chat.html?q={quote(q)}")
    await p.wait("document.querySelector('.msg.user')", 15)
    if wait_done:
        await wait_answer(p)


async def wait_answer(p):
    await p.wait("!document.querySelector('.msg .thinking, .caret') && document.getElementById('metrics').textContent.includes('소요')", 200)
    await asyncio.sleep(1)


async def scroll_into(p, container: str, target: str, offset: int = 10):
    await p.js(f"(() => {{ const c = document.querySelector({json.dumps(container)}), t = document.querySelector({json.dumps(target)});"
               f" if (c && t) c.scrollTop += t.getBoundingClientRect().top - c.getBoundingClientRect().top - {offset}; return true }})()")


# ---------------------------------------------------------------- 각 화면
async def processing(p):
    """F3019 처리 중 상태: 실행 단계·실시간 Tool 이력·생각 중 말풍선"""
    await viewport(p)
    await chat_new(p, "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해", wait_done=False)
    await p.wait("document.querySelectorAll('#timeline .tl-item.tool').length >= 3", 60)
    await shot(p, "f3019_processing.png", settle=0.3)
    await wait_answer(p)


async def plan_run(p):
    """R2 재계획 요청 하나로 F3002~F3011 화면을 찍는다"""
    await viewport(p, 1440, 1000)
    await chat_new(p, "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해")
    # 실행 과정: 위쪽(분석·계획) / 재계획 지점 / Tool 호출 상세
    await p.js("document.querySelector('.pane.console .pane-body').scrollTop = 0; true")
    await shot(p, "f3005_f3006_analyze_plan.png", ".pane.console", pad=0)
    await scroll_into(p, ".pane.console .pane-body", "#timeline .tl-item.replan", 140)
    await shot(p, "f3009_replan.png", ".pane.console", pad=0)
    await p.js("(() => { const g = document.querySelector('#timeline .tl-group'); if (g) { g.open = true; const d = g.querySelector('details'); if (d) d.open = true; } return true })()")
    await scroll_into(p, ".pane.console .pane-body", "#timeline .tl-group", 60)
    await shot(p, "f3002_f3007_tools.png", ".pane.console", pad=0)
    # 응답 말풍선 (결론·추천·재계획·제외·판단 기준 + 조건 칩)
    await scroll_into(p, "#messages", ".msg.bot:last-of-type", 10)
    await shot(p, "f3011_answer.png", ".msg.bot:last-of-type .bubble")
    # 후보 카드: 하늘·근거 탭 / 제외 후보
    await p.js("document.querySelector('.cand.r1 [data-t=sky]').click(); true")
    await scroll_into(p, "#messages", ".cand.r1", 10)
    await shot(p, "f3008_card_basis.png", ".cand.r1")
    # 제외 후보: '제외·기타 후보' 제목 + 첫 번째 제외 카드만 (화면보다 길어지지 않게)
    await p.js("(() => { const d = document.querySelector('details.more'); if (d) d.open = true;"
               " const c = d.querySelector('.cands > .cand'); c.id = 'first-excluded'; return true })()")
    await scroll_into(p, "#messages", "details.more", 10)
    await asyncio.sleep(1.5)
    r = await p.js("(() => { const a = document.querySelector('details.more > summary').getBoundingClientRect(),"
                   " b = document.getElementById('first-excluded').getBoundingClientRect();"
                   " return [b.left, a.top, b.width, b.bottom - a.top]; })()")
    res = await p.call("Page.captureScreenshot", format="png",
                       clip={"x": r[0] - 8, "y": r[1] - 8, "width": r[2] + 16, "height": r[3] + 16, "scale": 1})
    (OUT / "f3011_excluded.png").write_bytes(base64.b64decode(res["data"]))
    print("  saved req/f3011_excluded.png")


async def context(p):
    """F3010 대화 맥락: 귀가만 바꾸고 나머지 조건 유지"""
    await viewport(p, 1440, 1000)
    await chat_new(p, "내일 밤 서울에서 출발해서 별 보러 갈래")
    await p.js("document.getElementById('input').value = '귀가는 새벽 1시까지로 바꿔줘'; document.getElementById('send').click(); true")
    await p.wait("document.querySelectorAll('.msg.user').length >= 2", 10)
    await wait_answer(p)
    await scroll_into(p, "#messages", ".msg.user:nth-last-of-type(2)", 10)
    await p.js("(() => { const us = document.querySelectorAll('.msg.user'); const u = us[us.length - 1]; const m = document.getElementById('messages');"
               " m.scrollTop += u.getBoundingClientRect().top - m.getBoundingClientRect().top - 10; return true })()")
    await shot(p, "f3010_context.png", ".chatpane", pad=0)


async def rag(p):
    """F3022 RAG: 지식 질문 → 근거 문서·출처"""
    await viewport(p, 1440, 1000)
    await chat_new(p, "광공해가 뭐야? 별 보는 데 왜 문제야?")
    await scroll_into(p, "#messages", ".msg.bot:last-of-type", 10)
    await shot(p, "f3022_rag.png", None)


async def planner_worker(p):
    """F3021 Planner·Worker: 작업 목록·Worker LLM 재시도·로깅 Agent 검증 (8001)"""
    try:
        urllib.request.urlopen("http://localhost:8001/api/health", timeout=3)
    except Exception:
        print("  - 8001 (planner_worker) 백엔드 없음: 건너뜀")
        return
    await viewport(p, 1440, 1000)
    await chat_new(p, "오늘 밤 별마로천문데에서 별 보고 싶어. 새벽 4시까지 있을 수 있어", api_base="http://localhost:8001")
    await p.js("document.querySelector('.pane.console .pane-body').scrollTop = 0; true")
    await shot(p, "f3021_planner_worker.png", ".pane.console", pad=0)
    await p.js("localStorage.removeItem('apiBase'); true")


async def logs(p):
    """F3012~F3014 실행 기록, F3020 이상 판정·LLM 진단 (상한 도달 요청)"""
    await viewport(p, 1440, 1000)
    await chat_new(p, "아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해")
    await asyncio.sleep(12)          # 로깅 Agent 의 사후 판정 + LLM 진단 대기
    await p.goto(f"{cs.WEB}/logs.html")
    await p.wait("document.querySelector('#run-tl .tl-step')", 20)
    await p.wait("document.querySelector('.verdict.warn') || document.querySelector('.stat .badge.ok')", 30)
    await shot(p, "f3020_logs_warning.png", None)
    await p.js("(() => { const d = document.querySelector('details.raw'); d.open = true; return true })()")
    await scroll_into(p, "#detail", "details.raw", 10)
    await shot(p, "f3013_raw_events.png", ".pane.console", pad=0)


async def plans(p):
    """F3015 겹침 알림, F3016 수정·삭제, F3023 캘린더 등록 — 증빙용 계획은 찍은 뒤 지운다"""
    await viewport(p, 1440, 1000)
    base = {"site_name": "별마로천문대", "site_address": "강원 영월군 영월읍 천문대길 397", "site_lat": 37.1983, "site_lon": 128.4868,
            "goal": "stars", "status": "ok"}
    a = http("POST", "/api/plans", {**base, "title": "별마로천문대 관측 (증빙)", "night_date": "2026-11-28",
                                     "observe_start": "2026-11-28T21:00", "observe_end": "2026-11-29T01:00"})
    b = http("POST", "/api/plans", {**base, "site_name": "국립청소년우주센터", "site_lat": 34.6, "site_lon": 127.2,
                                     "title": "국립청소년우주센터 관측 (증빙)", "night_date": "2026-11-28",
                                     "observe_start": "2026-11-28T23:30", "observe_end": "2026-11-29T03:00"})
    pid = b["plan"]["id"]
    print(f"  겹침 알림(API 응답): {b['overlaps']}")
    try:
        await p.goto(f"{cs.WEB}/plans.html?id={pid}")
        await p.wait("document.querySelector('#detail .verdict.warn')", 20)
        await shot(p, "f3015_overlap.png", None)
        await p.js("document.getElementById('btn-edit').click(); true")
        await p.wait("document.querySelector('.modal #edit-form')", 10)
        await shot(p, "f3016_edit.png", ".modal")
        await p.js("document.querySelector('.modal [data-act=cancel]').click(); true")
        await asyncio.sleep(0.5)
        await p.js("document.getElementById('btn-del').click(); true")
        await p.wait("document.querySelector('.modal .modal-text')", 10)
        await shot(p, "f3016_delete.png", ".modal")
        await p.js("document.querySelector('.modal [data-act=cancel]').click(); true")
        await asyncio.sleep(0.5)
        # 캘린더 등록 (설정된 구현체: 로컬 또는 Google) → 결과 표시 → 내 일정 탭
        await p.js("document.getElementById('btn-cal').click(); true")
        await p.wait("document.querySelector('#cal-result .verdict')", 40)
        await shot(p, "f3023_calendar.png", None)
        await p.js("document.querySelector('.tabs [data-tab=sched]').click(); true")
        await p.wait("document.querySelector('#list .row')", 20)
        await shot(p, "f3023_schedule.png", None)
    finally:
        # 증빙용 일정·계획 정리
        try:
            ev = http("GET", "/api/schedule?start=2026-11-28&days=2")
            for e in ev.get("events", []):
                if str(e.get("plan_id")) in (str(a["plan"]["id"]), str(pid)):     # 구현체에 따라 문자열로 온다
                    http("DELETE", f"/api/schedule/{quote(str(e['id']), safe='')}")
                    print(f"  정리: 일정 {e['title']}")
        except Exception as e:  # noqa: BLE001
            print(f"  ! 일정 정리 실패: {e}")
        for x in (a["plan"]["id"], pid):
            http("DELETE", f"/api/plans/{x}")
        print("  정리: 증빙용 계획 2건 삭제")


async def trip(p):
    """확장 X3003 일정 짜기 (저장하지 않고 화면만)"""
    await viewport(p, 1440, 900)
    await chat_new(p, "이번 주 토요일 밤 서울에서 출발해서 별 보러 가고 싶어. 새벽 2시 전엔 집에 와야 해")
    await p.js("document.querySelector('.cand.r1 .edit-trip').click(); true")
    await p.wait("document.querySelector('#te-sum b')", 40)
    await p.js("document.getElementById('te-add-go').click(); true")
    await p.wait("document.getElementById('te-q')", 5)
    await p.js("document.getElementById('te-q').value='양재 꽃시장'; document.getElementById('te-go').click(); true")
    await p.wait("document.querySelector('#te-res .place')", 15)
    await p.js("document.querySelector('#te-res .place').click(); true")
    await p.wait("document.querySelector('#te-steps .trip.vertical')", 40)
    await shot(p, "x3003_trip.png", None, settle=3)
    await p.js("document.querySelector('.modal [data-act=cancel]').click(); true")


SHOTS = {"processing": processing, "plan": plan_run, "context": context, "rag": rag, "pw": planner_worker,
         "logs": logs, "plans": plans, "trip": trip}


async def main(names):
    OUT.mkdir(parents=True, exist_ok=True)
    cs.SHOTS.clear()
    for n in names:
        cs.SHOTS[n] = SHOTS[n]
    await cs.main(names)


if __name__ == "__main__":
    import os
    os.environ.setdefault("PYTHONIOENCODING", "utf-8")
    asyncio.run(main(sys.argv[1:] or list(SHOTS)))
