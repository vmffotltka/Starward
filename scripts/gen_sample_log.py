"""실행 로그 샘플 문서 생성 (명세 4.7: 대표 요청 1건의 전체 실행 로그 + 재계획 사례).

실행: python scripts/gen_sample_log.py   (먼저 scripts/run_scenarios.py)
결과: docs/verification/sample_run_log.md
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.stdout.reconfigure(encoding="utf-8")


def summarize(e: dict) -> str:
    p, t = e["payload"], e["type"]
    if t == "run_start":
        return f'요청: "{p.get("message")}" (모델 {p.get("model")}, {p.get("agent_mode")})'
    if t == "node_end":
        return f'{p.get("elapsed_ms")}ms {json.dumps(p.get("summary"), ensure_ascii=False)}'
    if t == "llm_call":
        return f'{p.get("purpose")} {p.get("elapsed_ms")}ms ok={p.get("ok")}'
    if t == "llm_decision":
        return f'**{p["kind"]} = {p["decision"]}** — 이유: {p.get("reason")}' + (f' / 추출 조건 {json.dumps(p.get("changes"), ensure_ascii=False)}' if p.get("changes") else "")
    if t == "plan_corrected":
        return "규칙 보정: " + " / ".join(p["fixes"])
    if t == "tool_call":
        return f'→ `{p["tool"]}` r{p.get("round")} `{json.dumps(p["args"], ensure_ascii=False)[:150]}`'
    if t == "tool_result":
        st = "ok" if p["ok"] else p["error"]["code"]
        return f'← `{p["tool"]}` **{st}** {p.get("elapsed_ms")}ms (API {p.get("api_calls")}, 캐시 {p.get("cache_hits")})'
    if t == "tool_reused":
        return f'↺ `{p["tool"]}` 호출 생략 — 라운드 {p.get("from_round")} 결과 재사용'
    if t == "judgment":
        return f'{p["site"]} {p["night"]}: **{p["status"]}** {p.get("observe") or ""} {"; ".join(p.get("reasons") or [])}'
    if t == "replan":
        return f'**재계획 {p["replan_count"]}회** — 원인 {p["cause_label"]} → {p["strategy_label"]} {json.dumps(p.get("change"), ensure_ascii=False)}'
    if t == "replan_stop":
        return f'**재계획 중단** ({p["reason"]})'
    if t == "origin_resolved":
        return f'출발지 좌표: {p["origin"]["name"]} ({p["origin"]["lat"]:.4f}, {p["origin"]["lon"]:.4f})'
    if t == "run_end":
        return f'**종료** status={p["status"]} replan={p["replan_count"]} {p["elapsed_ms"]}ms, LLM {p["llm_calls"]}회, Tool {p["tool_calls"]}회'
    return json.dumps({k: v for k, v in p.items() if k != "data"}, ensure_ascii=False)[:200]


def table(trace: list[dict]) -> list[str]:
    rows = ["| # | 단계 | 이벤트 | 내용 |", "|---|---|---|---|"]
    for e in trace:
        if e["type"] == "node_start":
            rows.append(f'| {e["seq"]} | **{e["node"]}** | 진입 | |')
            continue
        rows.append(f'| {e["seq"]} | {e["node"] or "-"} | {e["type"]} | {summarize(e).replace("|", "/")} |')
    return rows


def main() -> None:
    f = sorted((ROOT / "docs" / "verification").glob("scenarios_*.json"))[-1]
    data = {s["id"]: s for s in json.loads(f.read_text(encoding="utf-8"))}
    r2 = data["R2"]["turns"][0]
    r3 = data["R3"]["turns"][0]
    md = ["# 실행 로그 샘플", "", f"원본: `{f.name}` (로깅 Agent 가 저장하는 것과 같은 이벤트)", "",
          "## 1. 대표 요청 1건의 전체 실행 로그 — R2 (재계획 발생)", "",
          f"> {r2['message']}", "", f"결과: **{r2['status']}**, 재계획 {r2['replan_count']}회, "
          f"LLM {r2['metrics']['llm_calls']}회, Tool {r2['metrics']['tool_calls']}회, {r2['metrics']['elapsed_ms'] / 1000:.1f}초", ""]
    md += table(r2["trace"])
    md += ["", "### 최종 응답", "", "```", r2["reply"], "```", "",
           "## 2. 재계획이 상한까지 일어난 사례 — R3", "", f"> {r3['message']}", "",
           f"결과: **{r3['status']}**, 재계획 {r3['replan_count']}회", ""]
    md += ["| 회차 | 원인 | 전략 | 바뀐 실행 조건 |", "|---|---|---|---|"]
    md += [f'| {h["round"]} | {h["cause_label"]} | {h["strategy_label"]} | `{json.dumps(h["change"], ensure_ascii=False)}` |'
           for h in r3["replan_history"]]
    md += ["", "재계획 관련 이벤트:", ""] + [f"- {line}" for line in r3["trace_summary"] if "재계획" in line]
    md += ["", "### 최종 응답", "", "```", r3["reply"], "```"]
    out = ROOT / "docs" / "verification" / "sample_run_log.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"-> {out.relative_to(ROOT)} ({len(r2['trace'])} events)")


if __name__ == "__main__":
    main()
