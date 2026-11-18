"""메인 Agent LangGraph 구조를 mermaid 로 출력 (명세 4.2 증빙)."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from app.agent.graph import GRAPH  # noqa: E402

mermaid = GRAPH.get_graph().draw_mermaid()
out = ROOT / "docs" / "verification" / "agent_graph.md"
out.write_text("# 메인 Agent LangGraph 구조 (명세 4.2)\n\n`GRAPH.get_graph().draw_mermaid()` 출력\n\n```mermaid\n"
               + mermaid + "```\n", encoding="utf-8")
print(mermaid)
