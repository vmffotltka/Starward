"""심화 기능 vs 필수 기능 비교 (명세 4.9 "선택한 심화 기능이 동작하고, 필수 기능의 결과와 비교되어 있다").

같은 요청을 심화 기능 없이(필수 구조) / 있이 실행해 결과를 나란히 기록한다.
  F3020: 실행 로그만 저장(필수) vs 규칙 판정·진단(심화)  — logging_eval_check 결과 요약
  F3021: docs/verification/mode_comparison.md
  F3022: LLM 만으로 답변(필수 구조의 CHAT 수준) vs RAG 근거 답변(심화)
  F3023: 일정 미반영(CALENDAR_PROVIDER=off) vs 일정 반영(로컬 일정 저장소)

실행: python scripts/compare_deep.py
결과: docs/verification/deep_vs_base.md
"""
from __future__ import annotations

import json
import os
os.environ.setdefault("SAVE_CONVERSATIONS", "off")   # 검증 실행은 화면 대화 목록에 남기지 않음
import sys
from datetime import timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ["DB_PATH"] = str(ROOT / "data" / "verify_deep.db")
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")
Path(os.environ["DB_PATH"]).unlink(missing_ok=True)

from app.agent.graph import run_turn  # noqa: E402
from app.agent.llm import chat_text  # noqa: E402
from app.calendar_sync.providers import LocalCalendar  # noqa: E402
from app.config import now_kst  # noqa: E402

md: list[str] = []


def quote(text: str, n: int = 900) -> list[str]:
    t = (text or "").strip()
    t = t if len(t) <= n else t[:n] + " …"
    return ["> " + line if line else ">" for line in t.splitlines()]


def f3022() -> None:
    md.extend(["## F3022 RAG 검색 Tool — LLM 만으로 답변 vs 지식 문서 근거 답변", ""])
    for q in ("쌍둥이자리 유성우는 왜 생기는 거야?", "보현산천문대에는 어떤 망원경이 있어?"):
        base = chat_text("너는 천체 관측 도우미다. 한국어로 3문장 이내로 답한다.", q)
        deep = run_turn(None, q)
        tools = [p["tool"] for p in deep["plan"]]
        has_src = "wikipedia.org" in (deep["reply"] or "")
        md.extend([f"**질문**: {q}", "", "| | 필수 구조 (LLM 만) | 심화 (RAG Tool) |", "|---|---|---|",
                   f"| 사용 Tool | 없음 | {', '.join(tools)} |",
                   f"| 근거 문서·출처 | 없음 (검증 불가) | {'있음 (문서 제목·링크)' if has_src else '없음'} |", "",
                   "필수 구조 답변:", "", *quote(base, 500), "", "심화 답변:", "", *quote(deep["reply"]), ""])
        print(f"F3022 {q[:20]} tools={tools} sources={has_src}")


def f3023() -> None:
    md.extend(["## F3023 캘린더 연동 Tool — 일정 미반영 vs 일정 반영", ""])
    tomorrow = now_kst().date() + timedelta(days=1)
    LocalCalendar().create_event("야간 회의 (비교용)", f"{tomorrow}T01:00", f"{tomorrow}T03:30")
    q = "오늘 밤 별마로천문대에서 별 보고 싶어. 새벽 4시까지 있을 수 있어"
    rows = []
    for label, provider in (("필수 구조 (일정 미반영)", "off"), ("심화 (일정 반영)", "local")):
        os.environ["CALENDAR_PROVIDER"] = provider
        r = run_turn(None, q)
        c = r["candidates"][0] if r["candidates"] else {}
        rows.append(f"| {label} | {', '.join(p['tool'] for p in r['plan'])} | {r['status']} | "
                    f"{(c.get('observe') or ['-', '-'])[0][-5:]}~{(c.get('observe') or ['-', '-'])[1][-5:]} | "
                    f"{'; '.join(c.get('reasons') or []) or '-'} |")
        print(f"F3023 {provider} status={r['status']}")
    os.environ["CALENDAR_PROVIDER"] = "local"
    md.extend([f"**요청**: {q}  (그 밤 내 일정: 야간 회의 {tomorrow} 01:00~03:30)", "",
               "| 구조 | 계획 Tool | 결과 | 관측 구간 | 판단 사유 |", "|---|---|---|---|---|", *rows, "",
               "→ 필수 구조는 사용자가 그 시간에 다른 일정이 있다는 사실을 모르고 01:00~03:30 을 포함해 추천한다. "
               "심화 구조는 일정을 조회해 관측 가능 시간에서 빼고, 남은 시간이 최소 관측 시간에 못 미치면 사유와 함께 알린다.", ""])


def f3020() -> None:
    md.extend(["## F3020 이상 징후 판단 — 실행 로그만 저장 vs 규칙 판정·진단", ""])
    f = sorted((ROOT / "docs" / "verification").glob("logging_eval_check_*.json"))[-1]
    checks = json.loads(f.read_text(encoding="utf-8"))
    md.extend([f"원본: `{f.name}`", "",
               "| 같은 실행 로그 | 필수 구조 (로깅 Agent: 저장만) | 심화 (규칙 판정 + 이상 시 LLM 진단) |", "|---|---|---|"])
    for c in checks:
        if c["check"].startswith(("정상 실행", "같은 입력", "계획에 없던", "재계획 과다", "근거 이벤트")):
            md.append(f"| {c['check'].split(' ->')[0].split(' →')[0]} | 이벤트 저장 (판단 없음) | {c['check'].split('->')[-1].split('→')[-1].strip()} |")
    md.extend(["", "→ 필수 구조에서는 반복 호출·재계획 과다를 사람이 로그를 읽어야 알 수 있다. 심화 구조는 실행이 끝나면 규칙으로 판정하고, "
               "이상인 실행에만 LLM 이 원인(어느 Agent 쪽인지, 무엇을 고칠지)을 진단한다. 정상 실행에는 LLM 을 부르지 않는다.", ""])


def main() -> int:
    md.extend(["# 심화 기능 vs 필수 기능 비교 (명세 4.9)", "",
               f"- 실행: {now_kst():%Y-%m-%d %H:%M} KST, 실제 외부 API·LLM 호출", "",
               "| 심화 기능 | 비교 문서 |", "|---|---|",
               "| F3020 이상 징후 판단 | 아래 |",
               "| F3021 Planner·Worker | [mode_comparison.md](mode_comparison.md) — 재계획 횟수·LLM 호출 수·응답 시간·Worker LLM 켬/끔 |",
               "| F3022 RAG 검색 Tool | 아래 |", "| F3023 캘린더 연동 Tool | 아래 |", ""])
    f3020()
    f3022()
    f3023()
    out = ROOT / "docs" / "verification" / "deep_vs_base.md"
    out.write_text("\n".join(md) + "\n", encoding="utf-8")
    print(f"-> {out.relative_to(ROOT)}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
