"""F3021 구조 변경 전후 비교 — 단일 Agent vs Planner·Worker (Worker LLM 켬/끔).

실행: python scripts/compare_modes.py
결과: docs/verification/mode_comparison.md (+ .json)
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import statistics
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DB_PATH"] = str(ROOT / "data" / "verify_compare.db")
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")
Path(os.environ["DB_PATH"]).unlink(missing_ok=True)

from app.agent.graph import run_turn  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.tools import cache  # noqa: E402

CONFIGS = [
    ("단일 Agent", {"AGENT_MODE": "single", "WORKER_LLM": "on"}),
    ("Planner·Worker (Worker LLM 켬)", {"AGENT_MODE": "planner_worker", "WORKER_LLM": "on"}),
    ("Planner·Worker (Worker LLM 끔)", {"AGENT_MODE": "planner_worker", "WORKER_LLM": "off"}),
]
SCENARIOS = [
    ("R1 한 번에 충족", "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"),
    ("R2 재계획", "오늘이나 내일 밤 서울에서 출발해서 별 보고 새벽 2시 전엔 집에 와야 해"),
    ("R3 상한 도달", "아무 날이나 좋으니 서울에서 출발해서 별 보고 밤 8시까지는 집에 와야 해"),
    ("R4 예보 범위 밖", "12월 쌍둥이자리 유성우 보러 가고 싶어. 서울 출발이야"),
    ("R8 사실 조회", "오늘 서울 월몰 몇 시야?"),
    ("T1 관측지 오타", "오늘 밤 별마로천문데에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"),
]


def flow(trace: list[dict]) -> str:
    seq = [e["node"] for e in trace if e["type"] == "node_start"]
    out = []
    for n in seq:
        if not out or out[-1][0] != n:
            out.append([n, 1])
        else:
            out[-1][1] += 1
    return " → ".join(n if c == 1 else f"{n}×{c}" for n, c in out)


def main() -> int:
    rows = []
    for cname, env in CONFIGS:
        os.environ.update(env)
        for sname, msg in SCENARIOS:
            cache.clear()
            r = run_turn(None, msg)
            row = {"config": cname, "scenario": sname, "status": r["status"], "replan": r["replan_count"],
                   "llm": r["metrics"]["llm_calls"], "llm_by_node": r["metrics"]["llm_calls_by_node"],
                   "tool": r["metrics"]["tool_calls"], "ms": r["metrics"]["elapsed_ms"], "flow": flow(r["trace"])}
            rows.append(row)
            print(f"{cname:<30} {sname:<14} status={row['status']:<14} replan={row['replan']} llm={row['llm']} "
                  f"{row['llm_by_node']} tool={row['tool']} {row['ms']}ms")

    md = ["# 구조 변경 전후 비교 (F3021)", "",
          f"- 실행: {now_kst():%Y-%m-%d %H:%M} KST, 모델 {os.getenv('LLM_MODEL', 'gpt-4.1-mini')}, 실행마다 외부 API 캐시 초기화",
          "- 같은 요청 6개를 세 구조로 실행. LLM 호출 수는 요청 1건 기준 (로깅 Agent 의 사후 진단 제외)", "",
          "## 요청별 결과", "", "| 요청 | 구조 | 결과 | 재계획 | LLM 호출 (노드별) | Tool 호출 | 응답 시간 |", "|---|---|---|---|---|---|---|"]
    for s, _ in SCENARIOS:
        for c, _ in CONFIGS:
            r = next(x for x in rows if x["config"] == c and x["scenario"] == s)
            by = ", ".join(f"{k} {v}" for k, v in r["llm_by_node"].items())
            md.append(f"| {s} | {c} | {r['status']} | {r['replan']} | {r['llm']} ({by}) | {r['tool']} | {r['ms'] / 1000:.1f}s |")
    md += ["", "## 구조별 평균", "", "| 구조 | 평균 재계획 | 평균 LLM 호출 | 평균 응답 시간 | 추천·답변 성공 |", "|---|---|---|---|---|"]
    for c, _ in CONFIGS:
        rs = [x for x in rows if x["config"] == c]
        ok = sum(x["status"] in ("answered", "partial") for x in rs)
        md.append(f"| {c} | {statistics.mean(x['replan'] for x in rs):.2f} | {statistics.mean(x['llm'] for x in rs):.2f} | "
                  f"{statistics.mean(x['ms'] for x in rs) / 1000:.1f}s | {ok}/{len(rs)} |")
    md += ["", "## 실행 흐름", ""]
    for s, _ in SCENARIOS:
        md.append(f"**{s}**")
        md += [f"- {c}: `{next(x for x in rows if x['config'] == c and x['scenario'] == s)['flow']}`" for c, _ in CONFIGS]
        md.append("")
    out = ROOT / "docs" / "verification" / "mode_comparison.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    out.with_suffix(".json").write_text(json.dumps(rows, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n-> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
