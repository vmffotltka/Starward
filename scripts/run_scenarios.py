"""대표 시나리오 검증 (명세 4.7). 요청별 최종 응답·실행 로그·기대 동작 비교를 저장한다.

실행: python scripts/run_scenarios.py [R1 R2 ...]
결과: docs/verification/scenarios_<시각>.json  (+ 요약 출력)
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.agent.graph import run_turn  # noqa: E402
from app.config import now_kst  # noqa: E402

# (id, 경우, 메시지 목록, 기대: 마지막 턴의 status 후보, 추가 확인 함수)
SCENARIOS = [
    ("R1", "한 번에 충족", ["오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"],
     {"answered"}, lambda r: r["replan_count"] == 0),
    ("R2", "재계획 필요", ["오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해"],
     {"answered", "partial"}, lambda r: r["replan_count"] >= 1),
    ("R3", "상한 도달 (재계획 3회)", ["아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해"],
     {"limit_reached"}, lambda r: r["replan_count"] == 3),
    ("R3b", "상한 도달 (MAX_REPLAN=1 설정)", ["아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해"],
     {"limit_reached"}, lambda r: r["replan_count"] == 1),
    ("R3c", "바꿀 수 있는 조건 없음", ["금요일 밤 서울에서 출발해서 은하수 보고 저녁 7시 반 전엔 집에 와야 해"],
     {"exhausted"}, lambda r: "7시" in r["reply"] or "19:30" in r["reply"]),
    ("R4", "Tool 실패(예보 범위 밖)", ["12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야"],
     {"partial", "answered"}, lambda r: any(e["code"] == "NO_FORECAST" for e in r["errors"])),
    ("R5", "Tool 불필요", ["안녕! 이거 어떻게 쓰는 거야?"],
     {"chat"}, lambda r: r["metrics"]["tool_calls"] == 0),
    ("R6", "되묻기", ["새벽 2시 전엔 돌아와야 해"],
     {"asked"}, lambda r: r["metrics"]["tool_calls"] == 0),
    ("R7", "대화 맥락(후속 요청)", ["내일 밤 서울에서 출발해서 별 보러 갈래", "귀가는 새벽 1시까지로 바꿔줘"],
     {"answered", "partial", "limit_reached", "exhausted"},
     lambda r: r["conditions"]["기준"].get("origin") == "서울" and r["conditions"]["제약"].get("return_by") == "01:00"),
    ("R8", "사실 조회", ["오늘 서울 월몰 몇 시야?"],
     {"answered"}, lambda r: any(p["tool"] == "get_dark_windows" for p in r["plan"])),
]


ENV_OVERRIDES = {"R3b": {"MAX_REPLAN": "1"}}


def summarize_trace(trace: list[dict]) -> list[str]:
    out = []
    for ev in trace:
        t, p = ev["type"], ev["payload"]
        if t == "node_start":
            out.append(f"[{ev['seq']}] ▶ {ev['node']}")
        elif t == "tool_call":
            out.append(f"[{ev['seq']}]   → {p['tool']} (round {p.get('round')})")
        elif t == "tool_result":
            out.append(f"[{ev['seq']}]   ← {p['tool']} {'ok' if p['ok'] else p['error']['code']} {p.get('elapsed_ms')}ms cache={p.get('cache_hits')}")
        elif t == "replan":
            out.append(f"[{ev['seq']}] ↻ 재계획 {p['replan_count']}회: {p['cause_label']} → {p['strategy_label']}")
        elif t == "replan_stop":
            out.append(f"[{ev['seq']}] ■ 재계획 중단: {p['reason']}")
        elif t == "llm_decision":
            out.append(f"[{ev['seq']}]   LLM 판단({p['kind']}): {p['decision']} — {p.get('reason')}")
    return out


def main(only: set[str]) -> int:
    now = now_kst()
    results, fails = [], 0
    for sid, case, msgs, expect_status, extra in SCENARIOS:
        if only and sid not in only:
            continue
        session, turns = None, []
        env_override = ENV_OVERRIDES.get(sid, {})
        saved_env = {k: os.environ.get(k) for k in env_override}
        os.environ.update(env_override)
        try:
            for m in msgs:
                r = run_turn(session, m)
                session = r["session_id"]
                turns.append(r)
        finally:
            for k, v in saved_env.items():
                if v is None:
                    os.environ.pop(k, None)
                else:
                    os.environ[k] = v
        last = turns[-1]
        ok_status = last["status"] in expect_status
        try:
            ok_extra = bool(extra(last))
        except Exception as e:  # noqa: BLE001
            ok_extra = False
        passed = ok_status and ok_extra
        fails += not passed
        print(f"[{'PASS' if passed else 'FAIL'}] {sid} {case:<22} status={last['status']:<14} replan={last['replan_count']} "
              f"llm={last['metrics']['llm_calls']} tool={last['metrics']['tool_calls']} {last['metrics']['elapsed_ms']}ms"
              + ("" if ok_extra else "  (추가 조건 불만족)"))
        results.append({
            "id": sid, "case": case, "messages": msgs, "env_override": env_override,
            "expected_status": sorted(expect_status),
            "actual_status": last["status"], "pass": passed,
            "turns": [{"message": m, "status": t["status"], "reply": t["reply"], "conditions": t["conditions"],
                       "replan_count": t["replan_count"], "replan_history": t["replan_history"],
                       "errors": t["errors"], "metrics": t["metrics"],
                       "candidates": [{k: c[k] for k in ("no", "night", "status", "observe", "reasons")} | {"site": c["site"]["name"]}
                                      for c in t["candidates"]][:8],
                       "trace_summary": summarize_trace(t["trace"]), "trace": t["trace"]}
                      for m, t in zip(msgs, turns)],
        })
    out = ROOT / "docs" / "verification" / f"scenarios_{now:%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n{len(results) - fails}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main(set(sys.argv[1:])))
