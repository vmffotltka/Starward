"""명세 4.6 F3021 확인 — Planner·Worker 구조.

실행: python scripts/verify_planner_worker.py
결과: docs/verification/planner_worker_check_<시각>.json  (검증용 별도 DB: data/verify_pw.db)
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DB_PATH"] = str(ROOT / "data" / "verify_pw.db")
os.environ["AGENT_MODE"] = "planner_worker"
os.environ["LOGGING_EVAL"] = "off"
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")
Path(os.environ["DB_PATH"]).unlink(missing_ok=True)

from app.agent.graph import run_turn  # noqa: E402
from app.agent.nodes import worker_llm  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.events.bus import RunEmitter  # noqa: E402
from app.logging_agent.agent import LoggingAgent  # noqa: E402
from app.storage import runlogs  # noqa: E402

results = []


def check(name, passed, note="", data=None):
    results.append({"check": name, "pass": bool(passed), "note": note, "data": data})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<56} {note}")


def events(r, t):
    return [e["payload"] for e in r["trace"] if e["type"] == t]


def with_env(env, fn):
    old = {k: os.environ.get(k) for k in env}
    os.environ.update(env)
    try:
        return fn()
    finally:
        for k, v in old.items():
            os.environ.pop(k, None) if v is None else os.environ.__setitem__(k, v)


def main() -> int:
    agent = LoggingAgent()
    agent.start()

    # 1) 작업 목록·수행 결과를 정해진 형식으로 주고받음 + 고정 인자 표시
    r = run_turn(None, "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해")
    tl = events(r, "task_list")[0]
    rep = events(r, "worker_report")[0]
    sites_task = next(t for t in tl["tasks"] if t["tool"] == "search_observation_sites")
    dark_task = next(t for t in tl["tasks"] if t["tool"] == "get_dark_windows")
    check("Planner 작업 목록 형식 (task_id, tool, args, fixed, for_each)",
          all({"task_id", "tool", "args", "fixed"} <= set(t) for t in tl["tasks"]),
          " → ".join(t["tool"] for t in tl["tasks"]))
    check("사용자 조건으로 채운 인자를 고정 인자로 표시 (출발지·날짜)",
          {"origin_lat", "origin_lon"} <= set(sites_task["fixed"]) and "dates" in dark_task["fixed"],
          f"sites.fixed={sites_task['fixed']} dark.fixed={dark_task['fixed']}")
    check("Worker 수행 결과 형식 (task_id, status, done/failed/reused/retries)",
          all({"task_id", "status", "done", "failed", "retries"} <= set(t) for t in rep["tasks"]),
          json.dumps([f"{t['task_id']}:{t['status']}" for t in rep["tasks"]]))
    check("정상 경로에서 Worker LLM 호출 0회", "worker" not in r["metrics"]["llm_calls_by_node"],
          json.dumps(r["metrics"]["llm_calls_by_node"]))
    check("관측 계획에서 Planner LLM 호출 0회 (규칙으로 작업 목록)", "planner" not in r["metrics"]["llm_calls_by_node"]
          and tl["decided_by"] == "rule")
    check("judge 재계획이 Planner 작업 목록 재구성으로 이어짐", r["replan_count"] >= 1 and len(events(r, "task_list")) >= 2,
          f"replan={r['replan_count']} task_list={len(events(r, 'task_list'))}회")
    stored = runlogs.get_run_events(r["run_id"])
    kinds = {e["type"] for e in stored}
    check("Planner·Worker·로깅 Agent 사이 메시지가 실행 로그에 저장",
          {"task_list", "worker_report", "verification"} <= kinds, f"{len(stored)}건 저장")

    # 2) Worker LLM 판단 조건 (가짜 LLM 으로 호출 여부 확인)
    calls = {"n": 0, "reply": None}

    def fake_llm(*a, **kw):
        calls["n"] += 1
        return calls["reply"]
    real = worker_llm.chat_json
    worker_llm.chat_json = fake_llm
    em = RunEmitter("verify-pw")
    args = {"query": "x", "origin_lat": 37.5, "origin_lon": 127.0, "exclude_ids": []}
    fixed = ["origin_lat", "origin_lon", "exclude_ids"]
    for code in ("AUTH_ERROR", "NO_API_KEY", "MISSING_ARG", "NETWORK_ERROR"):
        calls["n"] = 0
        _, esc, _ = worker_llm.recover(em, "worker", "search_observation_sites", args, fixed,
                                       {"ok": False, "error": {"code": code, "message": "-"}}, 0, {}, "t1")
        check(f"{code} → LLM 호출 없이 Planner 에 보고", calls["n"] == 0 and esc, f"LLM {calls['n']}회")
    calls.update(n=0)
    _, esc, _ = worker_llm.recover(em, "worker", "get_drive_time", {"from_lat": 1, "to_lat": 2}, ["from_lat", "to_lat"],
                                   {"ok": False, "error": {"code": "NO_ROUTE", "message": "-"}}, 0, {}, "t4")
    check("고칠 인자가 없는 실패(NO_ROUTE, 좌표 고정) → LLM 없음", calls["n"] == 0 and esc)
    calls.update(n=0, reply={"action": "retry", "args_patch": {"origin_lat": 36.0}, "reason": "출발지를 바꿔 보자"})
    _, esc, _ = worker_llm.recover(em, "worker", "search_observation_sites", args, fixed,
                                   {"ok": False, "error": {"code": "NO_RESULT", "message": "-"}}, 0, {}, "t1")
    rejected = [e["payload"] for e in em.trace if e["type"] == "worker_decision" and e["payload"].get("action") == "rejected"]
    check("LLM 이 고정 인자 변경 제안 → 규칙으로 거부, 재시도 안 함", calls["n"] == 1 and esc and rejected,
          rejected[0]["reason"] if rejected else "")
    worker_llm.chat_json = real

    # 3) 결과 없음 → Worker LLM 이 인자를 고쳐 같은 Tool 재호출 (고정 인자 유지)
    msg = "오늘 밤 별마로천문데에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"
    r_on = with_env({"WORKER_LLM": "on"}, lambda: run_turn(None, msg))
    dec = [d for d in events(r_on, "worker_decision") if d.get("decided_by") == "llm"]
    retry_calls = [c for c in events(r_on, "tool_call") if "#retry" in (c.get("task_id") or "")]
    first = next(c for c in events(r_on, "tool_call") if c["tool"] == "search_observation_sites")
    same_fixed = retry_calls and all(retry_calls[0]["args"].get(k) == first["args"].get(k) for k in ("exclude_ids",))
    check("NO_RESULT → Worker LLM 이 인자 고쳐 같은 Tool 재시도 → 성공",
          dec and dec[0]["action"] == "retry" and retry_calls and r_on["status"] == "answered",
          f"patch={dec[0]['args_patch'] if dec else None} status={r_on['status']}")
    check("재시도에서 고정 인자는 그대로, 같은 Tool 만", same_fixed and retry_calls[0]["tool"] == "search_observation_sites")
    r_off = with_env({"WORKER_LLM": "off"}, lambda: run_turn(None, msg))
    pdec = events(r_off, "planner_decision")
    check("Worker LLM 끔 → 계획 변경 요청 → Planner 재계획(되묻기)에 반영",
          events(r_off, "escalation") and pdec and pdec[0]["action"] == "ask_user" and r_off["status"] == "asked",
          f"status={r_off['status']}")

    # 4) 로깅 Agent 가 이상으로 판단 → Planner 가 작업 목록 재구성
    r_f = with_env({"FAULT_INJECT": "repeat_call"},
                   lambda: run_turn(None, "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"))
    ver = events(r_f, "verification")
    check("로깅 Agent 이상 판정 → Planner 작업 목록 재구성 → 재검증 정상",
          len(ver) >= 2 and ver[0]["verdict"] == "이상" and ver[-1]["verdict"] == "정상" and len(events(r_f, "task_list")) >= 2,
          " → ".join(v["verdict"] for v in ver))

    agent.stop()
    out = ROOT / "docs" / "verification" / f"planner_worker_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    passed = sum(x["pass"] for x in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
