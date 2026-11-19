"""명세 4.3 ~ 4.5 확인 — 로깅 Agent·실행 로그, 계획 관리, 백엔드 API.

먼저 서버 실행:  uvicorn app.main:app --app-dir backend --port 8000
실행:           python scripts/verify_api.py [--base http://localhost:8000]
결과:           docs/verification/api_server_check_<시각>.json
"""
from __future__ import annotations

import ast
import json
import sys
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

BASE = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://localhost:8000"
results: list[dict] = []


def check(name: str, passed: bool, note: str = "") -> None:
    results.append({"check": name, "pass": bool(passed), "note": note})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<52} {note}")


def api(method: str, path: str, **kw):
    return requests.request(method, BASE + path, timeout=180, **kw)


def main() -> int:
    import os
    os.environ["SAVE_CONVERSATIONS"] = "off"      # 이 프로세스 안에서 직접 부르는 run_turn 은 화면 대화 목록에 남기지 않음
    from app.config import now_kst
    print(f"== 서버 API 확인 ({BASE}) ==\n")

    # ---------------------------------------------------------------- 4.5 구성
    h = api("GET", "/api/health").json()
    check("health: 키 설정 여부만 노출 (값 없음)", all(isinstance(v, bool) for v in h["keys"].values()), json.dumps(h["keys"]))
    check("health: 로깅 Agent 구독 중", h["logging_agent"]["running"], json.dumps(h["logging_agent"]))
    tools = api("GET", "/api/tools").json()
    ext = [t["name"] for t in tools if t["kind"] == "external"]
    loc = [t["name"] for t in tools if t["kind"] == "local"]
    check("tools: 외부 API 툴 5종 + 로컬 서버 API 툴 구분 등록", len(ext) == 5, f"external={ext} local={loc}")
    spec = api("GET", "/openapi.json").json()
    paths = sorted(spec["paths"])
    check("대화·계획·로그 API 가 서로 다른 경로", {"/api/chat", "/api/plans", "/api/logs"} <= set(paths), " ".join(paths))

    # ---------------------------------------------------------------- 4.3 이벤트·로그
    r = api("POST", "/api/chat", json={"message": "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"}).json()
    sid, trace = r["session_id"], r["trace"]
    types = {e["type"] for e in trace}
    check("이벤트: 단계 진입·종료 발행", {"node_start", "node_end"} <= types)
    tr = [e for e in trace if e["type"] == "tool_result"]
    check("이벤트: Tool 호출 요청·응답·소요 시간", any(e["type"] == "tool_call" for e in trace) and tr
          and all("elapsed_ms" in e["payload"] for e in tr), f"tool_result {len(tr)}건")
    dec = [e["payload"] for e in trace if e["type"] == "llm_decision"]
    check("이벤트: LLM 판단과 이유 (의도 분류·계획)", any(d["kind"] == "intent" and d.get("reason") for d in dec),
          "; ".join(f'{d["kind"]}={d["decision"]}' for d in dec))
    check("이벤트: 모든 이벤트에 세션 식별자", all(e["session_id"] == sid for e in trace))

    log = api("GET", f"/api/logs/{sid}").json()
    stored = [e for run in log["runs"] for e in run["events"]]
    check("로그: 발행한 이벤트가 모두 저장됨", len(stored) == len(trace), f"발행 {len(trace)} / 저장 {len(stored)}")
    seqs = [e["seq"] for e in log["runs"][0]["events"]]
    check("로그: 상세가 실행 순서대로", seqs == sorted(seqs) and seqs[0] == 1)

    r2 = api("POST", "/api/chat", json={"message": "안녕"}).json()
    sid2 = r2["session_id"]
    log2 = api("GET", f"/api/logs/{sid2}").json()
    check("로그: 세션별로 분리 (다른 세션과 섞이지 않음)",
          sid2 != sid and all(e["session_id"] == sid2 for run in log2["runs"] for e in run["events"]))
    lst = api("GET", "/api/logs").json()
    check("로그: 목록 조회", {sid, sid2} <= {s["session_id"] for s in lst}, f"{len(lst)}개 세션")
    put = api("PUT", f"/api/logs/{sid2}", json={})
    patch = api("PATCH", f"/api/logs/{sid2}", json={})
    check("로그: 수정 API 없음 (PUT/PATCH 405)", put.status_code == 405 and patch.status_code == 405,
          f"PUT {put.status_code}, PATCH {patch.status_code}")
    d = api("DELETE", f"/api/logs/{sid2}")
    check("로그: 삭제", d.status_code == 200 and api("GET", f"/api/logs/{sid2}").status_code == 404)

    # 로깅 Agent 가 LLM 을 쓰지 않음 (코드 정적 확인: llm 관련 import 없음)
    src = (ROOT / "backend/app/logging_agent/agent.py").read_text(encoding="utf-8")
    imports = [n for n in ast.walk(ast.parse(src)) if isinstance(n, (ast.Import, ast.ImportFrom))]
    mods = [(getattr(i, "module", None) or "") + ":" + ",".join(a.name for a in i.names) for i in imports]
    check("로깅 Agent: LLM 호출 코드 없음", not any("llm" in m.lower() or "openai" in m.lower() or "langchain" in m.lower() for m in mods),
          "; ".join(mods))

    # ---------------------------------------------------------------- 4.4 계획 관리
    night = now_kst().date().isoformat()
    base = {"site_name": "검증용 관측지", "night_date": night, "observe_start": f"{night}T21:00", "observe_end": f"{night}T23:00"}
    c1 = api("POST", "/api/plans", json=base)
    p1 = c1.json()["plan"]
    check("계획: 저장 (핵심 값 + 생성 일시)", c1.status_code == 201 and p1["created_at"] and p1["night_date"] == night,
          f'#{p1["id"]} {p1["title"]}')
    c2 = api("POST", "/api/plans", json={**base, "site_name": "겹치는 관측지", "observe_start": f"{night}T22:00", "observe_end": f"{night}T23:30"}).json()
    check("계획: 같은 날 시간이 겹치면 저장하고 겹침 알림", c2["plan"]["id"] and any(o["id"] == p1["id"] for o in c2["overlaps"]),
          json.dumps(c2["overlaps"], ensure_ascii=False))
    check("계획: 목록·상세 조회", any(p["id"] == p1["id"] for p in api("GET", "/api/plans").json())
          and api("GET", f'/api/plans/{p1["id"]}').json()["site_name"] == "검증용 관측지")
    u = api("PUT", f'/api/plans/{p1["id"]}', json={"observe_start": f"{night}T20:00", "memo": "수정됨"}).json()
    check("계획: 핵심 값 수정", u["plan"]["observe_start"].endswith("20:00") and u["plan"]["memo"] == "수정됨")
    bad = api("POST", "/api/plans", json={**base, "observe_end": f"{night}T20:00"})
    check("계획: 잘못된 값 거부 (종료 < 시작)", bad.status_code == 422, bad.json()["detail"])
    bad2 = api("POST", "/api/plans", json={"site_name": "x"})
    check("계획: 필수 값 누락 거부 (오류 상세 숨김)", bad2.status_code == 422 and "Traceback" not in bad2.text, bad2.json()["detail"])
    for p in (p1, c2["plan"]):
        api("DELETE", f'/api/plans/{p["id"]}')
    check("계획: 삭제", api("GET", f'/api/plans/{p1["id"]}').status_code == 404)

    # ---------------------------------------------------------------- 스트리밍
    events, result, sid3 = [], None, None
    with requests.post(BASE + "/api/chat/stream", json={"message": "안녕! 사용법 알려줘"}, stream=True, timeout=120) as s:
        kind = None
        for line in s.iter_lines(decode_unicode=True):
            if line.startswith("event:"):
                kind = line[6:].strip()
            elif line.startswith("data:") and kind:
                data = json.loads(line[5:])
                if kind == "trace":
                    events.append(data)
                elif kind == "result":
                    result = data
                elif kind == "session":
                    sid3 = data["session_id"]
    check("스트리밍: 실행 이벤트 실시간 수신 후 최종 결과", bool(events) and result and result["status"] == "chat",
          f"이벤트 {len(events)}건")

    # ---------------------------------------------------------------- 로깅 Agent 분리
    from app.agent.graph import run_turn
    from app.events.bus import bus
    check("분리: 이 프로세스에는 구독자가 없음", bus.subscriber_count() == 0)
    r = run_turn(None, "안녕")
    check("분리: 로깅 Agent 없이도 메인 Agent 정상 응답", r["status"] == "chat" and r["trace"], f"status={r['status']}")

    def broken(ev):
        raise RuntimeError("로깅 Agent 고장")
    unsub = bus.subscribe(broken)
    r = run_turn(None, "안녕")
    unsub()
    check("분리: 로깅 Agent 가 고장 나도 메인 Agent 정상 응답", r["status"] == "chat", f"status={r['status']}")

    # 검증 요청이 화면의 대화 목록에 남지 않게 정리 (실행 로그는 검증 근거라 남긴다)
    for s_id in (sid, sid2, sid3):
        if s_id:
            api("DELETE", f"/api/conversations/{s_id}")

    out = ROOT / "docs" / "verification" / f"api_server_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(r["pass"] for r in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
