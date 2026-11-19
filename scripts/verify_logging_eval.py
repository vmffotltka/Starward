"""명세 4.6 F3020 확인 — 로깅 Agent 이상 징후 판단.

실행: python scripts/verify_logging_eval.py
결과: docs/verification/logging_eval_check_<시각>.json
(검증용 별도 DB 사용: data/verify_eval.db)
"""
from __future__ import annotations

import copy
import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
import uuid
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DB_PATH"] = str(ROOT / "data" / "verify_eval.db")
os.environ["LOGGING_EVAL"] = "off"            # 자동 평가 대신 아래에서 직접 평가
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.agent import llm  # noqa: E402
from app.agent.graph import run_turn  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.logging_agent.agent import LoggingAgent  # noqa: E402
from app.storage import runlogs  # noqa: E402

Path(os.environ["DB_PATH"]).unlink(missing_ok=True)
results: list[dict] = []
llm_calls = {"n": 0}
_real_chat_json = llm.chat_json


def counting_chat_json(*a, **kw):
    llm_calls["n"] += 1
    return _real_chat_json(*a, **kw)


def check(name: str, passed: bool, note="", data=None) -> None:
    results.append({"check": name, "pass": bool(passed), "note": note, "data": data})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<50} {note}")


def replay(agent: LoggingAgent, events: list[dict]) -> str:
    """이벤트 묶음을 새 run 으로 로깅 Agent 에 흘려보낸다 (실제 수집 경로 그대로)."""
    run_id = "syn-" + uuid.uuid4().hex[:8]
    for i, ev in enumerate(events, 1):
        agent.on_event({**ev, "event_id": uuid.uuid4().hex, "run_id": run_id, "seq": i})
    return run_id


def evaluate(agent, run_id, session_id, label):
    before = llm_calls["n"]
    ev = agent.evaluate_run(run_id, session_id)
    used = llm_calls["n"] - before
    warns = [w["rule"] for w in ev["result"].get("warnings", [])]
    print(f"       {label}: 판정={ev['verdict']} 경고={warns} 진단 LLM 호출={used}"
          + (f"\n       진단: {ev['diagnosis']}" if ev.get("diagnosis") else ""))
    return ev, used, warns


def main() -> int:
    llm.chat_json = counting_chat_json        # 진단에서 LLM 호출 수를 센다
    agent = LoggingAgent()
    agent.start()                              # 메인 Agent 이벤트를 실제 버스로 수집

    # 1) 정상 실행 -> 정상, LLM 호출 0
    r1 = run_turn(None, "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어")
    sid = r1["session_id"]
    ev, used, warns = evaluate(agent, r1["run_id"], sid, "정상 실행(R1)")
    check("정상 실행 -> '정상', 진단 LLM 호출 없음", ev["verdict"] == "정상" and used == 0 and not ev["diagnosis"])
    base = runlogs.get_run_events(r1["run_id"])

    # 2) 같은 Tool·같은 입력 반복 호출
    evs = copy.deepcopy(base)
    end = evs.pop()                             # run_end
    call = next(e for e in evs if e["type"] == "tool_call")
    res = next(e for e in evs if e["type"] == "tool_result" and e["payload"]["tool"] == call["payload"]["tool"])
    evs += [copy.deepcopy(call), copy.deepcopy(res), end]
    rid = replay(agent, evs)
    ev, used, warns = evaluate(agent, rid, sid, "반복 호출")
    check("같은 입력 반복 호출 -> 이상(repeat_call) + 진단", "repeat_call" in warns and used == 1 and ev["diagnosis"],
          f"진단 측: {(ev['diagnosis'] or {}).get('side')}", ev)

    # 3) 계획에 없던 Tool 호출
    evs = copy.deepcopy(base)
    end = evs.pop()
    evs += [{**copy.deepcopy(call), "payload": {"tool": "get_astro_events", "args": {"month": 12}, "round": 0}},
            {**copy.deepcopy(res), "payload": {"tool": "get_astro_events", "ok": True, "round": 0}}, end]
    rid = replay(agent, evs)
    ev, used, warns = evaluate(agent, rid, sid, "계획 외 호출")
    check("계획에 없던 Tool 호출 -> 이상(unplanned_call) + 진단", "unplanned_call" in warns and used == 1, data=ev)

    # 4) 재계획 과다 (실제 실행: 상한 3회 도달)
    r3 = run_turn(None, "아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해")
    ev, used, warns = evaluate(agent, r3["run_id"], r3["session_id"], f"재계획 {r3['replan_count']}회 실행")
    check("재계획 과다(상한 도달) -> 이상(excessive_replan) + 진단",
          "excessive_replan" in warns and used == 1, f"replan={r3['replan_count']}", ev)

    # 5) 근거 이벤트 없음 -> 판정 불가, LLM 없음
    evs = [e for e in copy.deepcopy(base) if e["type"] not in ("run_start", "run_end")]
    rid = replay(agent, evs)
    ev, used, _ = evaluate(agent, rid, sid, "시작·종료 이벤트 없음")
    check("근거 이벤트 없음 -> '판정 불가' (이상 없음 아님), LLM 없음", ev["verdict"] == "판정 불가" and used == 0)

    evs = [e for e in copy.deepcopy(base) if not (e["type"] in ("llm_decision", "plan_corrected")
                                                   and e["payload"].get("kind", "plan") == "plan")]
    rid = replay(agent, evs)
    ev, used, _ = evaluate(agent, rid, sid, "계획 이벤트 없음")
    check("Tool 호출은 있는데 계획 이벤트 없음 -> '판정 불가'", ev["verdict"] == "판정 불가" and used == 0,
          json.dumps(ev["result"].get("unknown_rules"), ensure_ascii=False))

    # 6) 진단이 실패해도 판정은 남는다
    def failing(*a, **kw):
        llm_calls["n"] += 1
        raise llm.LLMError("API_ERROR", "테스트용 진단 실패")
    llm.chat_json = failing
    evs = copy.deepcopy(base)
    end = evs.pop()
    evs += [copy.deepcopy(call), copy.deepcopy(res), end]
    rid = replay(agent, evs)
    ev, used, warns = evaluate(agent, rid, sid, "진단 실패")
    check("진단 실패 -> 판정·경고는 그대로, 진단만 실패 기록",
          ev["verdict"] == "이상" and warns and ev["diagnosis"] == {"ok": False, "error": "API_ERROR"})
    check("진단은 판정과 분리 저장 (경고 수에 섞이지 않음)", ev["warning_count"] == len(warns))
    llm.chat_json = counting_chat_json

    # 7) 메인 Agent 가 판정을 참조
    r = run_turn(sid, "안녕")
    refs = [e["payload"] for e in r["trace"] if e["type"] == "evaluation_referenced"]
    check("메인 Agent 가 직전 판정을 참조 (evaluation_referenced 이벤트)", bool(refs),
          json.dumps(refs[:1], ensure_ascii=False)[:200])

    agent.stop()
    out = ROOT / "docs" / "verification" / f"logging_eval_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    passed = sum(r["pass"] for r in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
