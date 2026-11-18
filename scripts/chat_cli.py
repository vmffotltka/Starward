"""터미널에서 메인 Agent 실행 (서버 없이).

    python scripts/chat_cli.py "오늘 밤 별마로천문대에서 별 보고 싶어"            # 한 번
    python scripts/chat_cli.py "메시지1" "메시지2"                               # 같은 세션으로 이어서
    python scripts/chat_cli.py --trace "..."                                    # 실행 단계·Tool 호출 이력 출력
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.agent.graph import run_turn  # noqa: E402


def show_trace(trace: list[dict]) -> None:
    for ev in trace:
        t, p, node = ev["type"], ev["payload"], ev["node"] or "-"
        if t in ("node_start",):
            continue
        if t == "node_end":
            print(f"   [{ev['seq']:>3}] {node:<8} 종료 {p.get('elapsed_ms')}ms {json.dumps(p.get('summary'), ensure_ascii=False)}")
        elif t == "tool_call":
            print(f"   [{ev['seq']:>3}] {node:<8} → {p['tool']} r{p.get('round')} {json.dumps(p['args'], ensure_ascii=False)[:140]}")
        elif t == "tool_result":
            st = "ok" if p["ok"] else p["error"]["code"]
            print(f"   [{ev['seq']:>3}] {node:<8} ← {p['tool']} {st} {p.get('elapsed_ms')}ms api={p.get('api_calls')} cache={p.get('cache_hits')}")
        elif t in ("llm_decision", "replan", "replan_stop", "plan_corrected", "judgment", "llm_call", "run_end", "nights_from_events", "plan_saved"):
            short = {k: v for k, v in p.items() if k not in ("data",)}
            print(f"   [{ev['seq']:>3}] {node:<8} * {t} {json.dumps(short, ensure_ascii=False)[:260]}")


def main(argv: list[str]) -> None:
    trace = "--trace" in argv
    msgs = [a for a in argv if a != "--trace"]
    sid = None
    for m in msgs:
        print(f"\n>>> {m}")
        r = run_turn(sid, m)
        sid = r["session_id"]
        if trace:
            show_trace(r["trace"])
        print(f"\n[status={r['status']} intent={r['intent']} replan={r['replan_count']} "
              f"llm={r['metrics']['llm_calls']} tool={r['metrics']['tool_calls']} {r['metrics']['elapsed_ms']}ms]")
        print(r["reply"])


if __name__ == "__main__":
    main(sys.argv[1:])
