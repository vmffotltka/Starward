"""명세 4.6 F3022 확인 — RAG 검색 Tool.

실행: python scripts/verify_rag.py   (먼저 scripts/build_rag_index.py 로 색인)
결과: docs/verification/rag_check_<시각>.json
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from app.agent.graph import run_turn  # noqa: E402
from app.config import now_kst  # noqa: E402
from app.tools import registry  # noqa: E402

results = []


def check(name, passed, note="", data=None):
    results.append({"check": name, "pass": bool(passed), "note": note, "data": data})
    print(f"[{'PASS' if passed else 'FAIL'}] {name:<52} {note}")


def plan_tools(r):
    return [p["tool"] for p in r["plan"]]


def main() -> int:
    spec = next(t for t in registry.describe() if t["name"] == "search_astro_guide")
    check("RAG Tool 정의 (로컬 서버 API 툴)", spec["kind"] == "local", spec["description"][:60] + "…")

    res = registry.call("search_astro_guide", {"query": "쌍둥이자리 유성우의 모체", "k": 3})
    check("Tool 직접 호출: 근거 문단·출처 반환", res["ok"] and res["data"]["hits"][0]["url"].startswith("https://ko.wikipedia.org"),
          " / ".join(f'{h["title"]}({h["score"]})' for h in res["data"]["hits"]) if res["ok"] else res["error"]["code"])

    for q in ("쌍둥이자리 유성우는 왜 생기는 거야?", "광공해가 뭐야? 별 보는 데 왜 문제야?", "초보가 쌍안경으로 볼 만한 천체 알려줘"):
        r = run_turn(None, q)
        tools = plan_tools(r)
        has_src = "근거 문서" in (r["reply"] or "") and "wikipedia.org" in (r["reply"] or "")
        check(f"지식 질문 → RAG 선택·근거 표시: {q[:18]}", "search_astro_guide" in tools and has_src,
              f"intent={r['intent']} plan={tools}", {"reply": r["reply"], "plan": tools})
        print("       " + (r["reply"] or "").replace("\n", "\n       ")[:600])

    r = run_turn(None, "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어")
    check("관측 계획 요청에는 RAG 를 쓰지 않음", "search_astro_guide" not in plan_tools(r), f"plan={plan_tools(r)}")

    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as empty:
        os.environ["RAG_DIR"] = empty
        res = registry.call("search_astro_guide", {"query": "유성우"})
        check("색인 없음 → NO_INDEX", not res["ok"] and res["error"]["code"] == "NO_INDEX", res.get("error", {}).get("message", ""))
        r = run_turn(None, "유성우는 왜 생겨?")
        check("색인 없음 → '아직 모으지 못했다' 응답", "모으지 못했" in (r["reply"] or ""), (r["reply"] or "")[:80])
        os.environ.pop("RAG_DIR")

    out = ROOT / "docs" / "verification" / f"rag_check_{now_kst():%Y%m%d_%H%M}.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    passed = sum(x["pass"] for x in results)
    print(f"\n{passed}/{len(results)} 통과 -> {out.relative_to(ROOT)}")
    return 0 if passed == len(results) else 1


if __name__ == "__main__":
    sys.exit(main())
