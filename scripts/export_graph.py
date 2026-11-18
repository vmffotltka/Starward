"""메인 Agent LangGraph 구조를 mermaid 로 출력 (명세 4.2 증빙, F3021 구조 비교)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from app.agent.graph import GRAPH, GRAPH_PW  # noqa: E402

single = GRAPH.get_graph().draw_mermaid()
pw = GRAPH_PW.get_graph().draw_mermaid()
out = ROOT / "docs" / "verification" / "agent_graph.md"
out.write_text(
    "# 메인 Agent LangGraph 구조\n\n`GRAPH.get_graph().draw_mermaid()` 출력\n\n"
    "## 단일 Agent (AGENT_MODE=single, 필수 구조 — 명세 4.2)\n\n```mermaid\n" + single + "```\n\n"
    "## Planner·Worker (AGENT_MODE=planner_worker, 심화 F3021)\n\n```mermaid\n" + pw + "```\n",
    encoding="utf-8")
print(single)
print(pw)
