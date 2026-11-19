"""화면 캡처 (docs/screenshots/). Edge 를 헤드리스로 띄우고 DevTools 프로토콜로 조작한다.

준비: 백엔드(8000)와 정적 서버(5500)가 떠 있어야 한다.
    python -m uvicorn app.main:app --app-dir backend --port 8000
    python -m http.server 5500 -d frontend
키 누락 화면(05)은 키 없는 백엔드를 8001 에 띄웠을 때만 찍는다.
    ENV_FILE=none python -m uvicorn app.main:app --app-dir backend --port 8001

    python scripts/capture_screens.py            # 전부
    python scripts/capture_screens.py home chat  # 일부
"""
from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path
from urllib.parse import quote

import websockets

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "screenshots"
WEB = "http://localhost:5500"
PORT = 9333
W, H = 1440, 900

EDGE = next((p for p in [
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
] if os.path.exists(p)), None)

Q_REPLAN = "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해"
Q_FAR = "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야"


class Page:
    def __init__(self, ws):
        self.ws, self.n, self.pending = ws, 0, {}

    async def call(self, method, **params):
        self.n += 1
        mid = self.n
        await self.ws.send(json.dumps({"id": mid, "method": method, "params": params}))
        while True:
            msg = json.loads(await self.ws.recv())
            if msg.get("id") == mid:
                if "error" in msg:
                    raise RuntimeError(f"{method}: {msg['error']}")
                return msg.get("result", {})

    async def js(self, expr):
        r = await self.call("Runtime.evaluate", expression=expr, returnByValue=True, awaitPromise=True)
        return r.get("result", {}).get("value")

    async def goto(self, url):
        await self.call("Page.navigate", url=url)
        await self.wait("document.readyState === 'complete'", 20)

    async def wait(self, expr, timeout=30.0):
        end = time.time() + timeout
        while time.time() < end:
            try:
                if await self.js(f"!!({expr})"):
                    return True
            except RuntimeError:
                pass
            await asyncio.sleep(0.4)
        print(f"  ! 대기 시간 초과: {expr}")
        return False

    async def shot(self, name, settle=1.2):
        await self.js("document.fonts && document.fonts.ready.then(() => true)")
        await asyncio.sleep(settle)
        r = await self.call("Page.captureScreenshot", format="png")
        (OUT / name).write_bytes(base64.b64decode(r["data"]))
        print(f"  saved {name}")


async def new_chat(p: Page, q: str, api_base: str | None = None):
    await p.goto(f"{WEB}/chat.html")
    await p.js("localStorage.clear(); true")
    if api_base:
        await p.js(f"store.set('apiBase', {json.dumps(api_base)}); true")
    await p.goto(f"{WEB}/chat.html?q={quote(q)}")
    await p.wait("document.querySelector('.msg.user')", 15)
    # 답변 스트리밍이 끝나고(커서 사라짐) 최종 결과가 그려질 때까지
    await p.wait("!document.querySelector('.msg .thinking, .caret') && document.querySelectorAll('.msg.bot').length"
                 " && document.getElementById('metrics').textContent.includes('소요')", 180)


async def home(p):
    await p.goto(f"{WEB}/index.html")
    await p.wait("document.querySelector('.tonight .rb-row')", 40)
    await p.shot("00_home.png", 2.5)


async def sky(p):
    await p.goto(f"{WEB}/index.html")
    await p.wait("document.querySelector('#sky-chart svg circle') && document.querySelector('.tcard .sky-thumb.done')", 40)
    await p.js("window.scrollTo(0, document.getElementById('tonight-sky').offsetTop - 20); true")
    await p.shot("07_tonight_sky.png", 2)


async def guide(p):
    await p.goto(f"{WEB}/chat.html")
    await p.js("localStorage.setItem('sideTab', 'guide'); true")
    await p.goto(f"{WEB}/chat.html")
    await p.wait("document.querySelector('#guide-list .gi .sky-thumb.done')", 40)
    await p.js("document.querySelector('#guide-list .gi.planet').click(); true")
    await p.wait("document.querySelector('.modal .sd-table') && document.querySelector('.sky-thumb.sky-hero.done')", 10)
    await p.shot("08_sky_guide.png", 1.5)


async def simulator(p):
    await p.goto(f"{WEB}/index.html")
    await p.wait("typeof openSkySim === 'function' && SKY.data", 30)
    # 달 없는 12월 초 저녁, 어두운 관측지 — 은하수와 백조자리
    await p.js("openSkySim({lat: 37.1983, lon: 128.4868, name: '별마로천문대', date: '2026-12-08', at: '2026-12-08T19:30',"
               " focus: {key: 'Cyg', name: '백조자리'}, bortle: 2, bortleNote: '추정'}); true")
    await p.wait("document.getElementById('sim-info') && document.getElementById('sim-info').innerText.includes('맨눈')", 30)
    await p.shot("09_sky_simulator.png", 2)


async def apidocs(p):
    await p.goto("http://localhost:8000/docs")
    await p.wait("document.querySelectorAll('.opblock').length > 20", 30)
    await p.call("Emulation.setDeviceMetricsOverride", width=W, height=2600, deviceScaleFactor=1, mobile=False)
    await p.shot("04_api_docs.png", 2)
    await p.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)


async def pages(p):
    await p.goto(f"{WEB}/guide.html")
    await p.js("localStorage.removeItem('place'); true")
    await p.goto(f"{WEB}/guide.html")
    await p.wait("document.querySelector('#gallery .tcard .sky-thumb.done') && document.querySelector('.ev-list')", 40)
    await p.js("window.scrollTo(0, 560); true")
    await p.shot("10_guide_page.png", 2)
    await p.goto(f"{WEB}/observatories.html")
    await p.wait("document.querySelector('.od-cells') && document.querySelector('#od-drive .mono')", 40)
    await p.shot("11_observatories.png", 3)
    await p.goto(f"{WEB}/sky.html?lat=37.1983&lon=128.4868&name=%EB%B3%84%EB%A7%88%EB%A1%9C%EC%B2%9C%EB%AC%B8%EB%8C%80"
                 "&date=2026-12-08&at=2026-12-08T19:30&focus=Cyg&fname=%EB%B0%B1%EC%A1%B0%EC%9E%90%EB%A6%AC&b=2")
    await p.wait("document.querySelector('#sim-info') && document.getElementById('sim-info').innerText.includes('맨눈')", 40)
    await p.shot("12_sky_page.png", 2)
    await p.js("localStorage.removeItem('place'); true")


async def chat(p):
    await new_chat(p, Q_REPLAN)
    # 첫 추천 카드가 보이도록 대화를 맞춘다
    await p.js("(() => { const c = document.querySelector('.cand'); const m = document.getElementById('messages');"
               " if (c) m.scrollTop += c.getBoundingClientRect().top - m.getBoundingClientRect().top - 120; return true })()")
    await p.wait("document.querySelector('.cand.r1 .trip-map svg, .cand.r1 .trip-map .map-canvas')", 20)
    await asyncio.sleep(1.5)       # 지도가 다 그려져 카드 높이가 바뀐 뒤 다시 맞춘다
    await p.js("(() => { const c = document.querySelector('.cand.r1') || document.querySelector('.cand'); const m = document.getElementById('messages');"
               " if (c) m.scrollTop += c.getBoundingClientRect().top - m.getBoundingClientRect().top - 12; return true })()")
    await p.shot("01_chat_result.png", 1)


async def plans(p):
    # 가장 최근에 저장한 계획을 연다 (볼거리 등 최신 저장 항목이 보이게)
    try:
        latest = max(x["id"] for x in json.load(urllib.request.urlopen("http://localhost:8000/api/plans", timeout=10)))
    except Exception:
        latest = None
    await p.goto(f"{WEB}/plans.html" + (f"?id={latest}" if latest else ""))
    await p.wait("document.querySelector('#detail .rb-row, #detail .kv')", 20)
    await p.shot("02_plans.png")


async def logs(p):
    await p.goto(f"{WEB}/logs.html")
    await p.wait("document.querySelector('#run-tl .tl-step')", 20)
    await p.shot("03_logs.png")


async def keymissing(p):
    try:
        urllib.request.urlopen("http://localhost:8001/api/health", timeout=3)
    except Exception:
        print("  - 8001 백엔드 없음: 05 건너뜀")
        return
    await new_chat(p, Q_REPLAN, "http://localhost:8001")
    await p.shot("05_api_key_missing.png")
    await p.js("localStorage.clear(); true")


async def toolfail(p):
    await new_chat(p, Q_FAR)
    await p.shot("06_tool_failure_no_forecast.png")


SHOTS = {"home": home, "sky": sky, "guide": guide, "simulator": simulator, "pages": pages, "apidocs": apidocs, "chat": chat, "plans": plans, "logs": logs, "keymissing": keymissing, "toolfail": toolfail}


async def main(names):
    OUT.mkdir(parents=True, exist_ok=True)
    prof = tempfile.mkdtemp(prefix="edgecap-")
    proc = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu", "--hide-scrollbars", f"--window-size={W},{H}",
                             f"--remote-debugging-port={PORT}", f"--user-data-dir={prof}", "about:blank"],
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    try:
        for _ in range(50):
            try:
                targets = json.load(urllib.request.urlopen(f"http://127.0.0.1:{PORT}/json"))
                page = next(t for t in targets if t["type"] == "page")
                break
            except Exception:
                time.sleep(0.2)
        async with websockets.connect(page["webSocketDebuggerUrl"], max_size=64 * 1024 * 1024) as ws:
            p = Page(ws)
            await p.call("Page.enable")
            await p.call("Emulation.setDeviceMetricsOverride", width=W, height=H, deviceScaleFactor=1, mobile=False)
            for n in names:
                print(n)
                await SHOTS[n](p)
    finally:
        proc.terminate()


if __name__ == "__main__":
    if not EDGE:
        sys.exit("Edge 를 찾을 수 없어요")
    asyncio.run(main(sys.argv[1:] or list(SHOTS)))
