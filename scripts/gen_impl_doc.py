"""docs/implementation.md 생성 — 요구사항별 구현 설명 + 실제 소스에서 뽑은 주요 코드 + 증빙 화면.

코드는 손으로 옮기지 않고 소스에서 직접 잘라 온다 (Python 은 ast 로 함수·클래스 위치, JS 는 시작 문자열부터 N줄).
소스가 바뀌면 다시 실행:  python scripts/gen_impl_doc.py
"""
from __future__ import annotations

import ast
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "docs" / "implementation.md"
B = "backend/app/"

# (번호, 이름, 구현 설명, [증빙 화면], [(파일, 심볼 또는 're:시작 문자열', 최대 줄 수)])
SPEC: list[tuple[str, list[tuple]]] = [
    ("Tool (F3001 ~ F3004)", [
        ("F3001", "Tool 명세 정의 및 등록",
         "모든 Tool 은 `Tool` 객체(이름 · '언제 쓰는가' 설명 · Pydantic 입력 스키마 · 출력 설명)로 레지스트리에 등록되고, Agent 에는 "
         "이름·설명·스키마만 넘긴다(`spec()`). `run()` 이 입력 검증 → 실행 → 예외를 `ok=false` + 실패 코드로 바꾸므로 어떤 예외도 밖으로 나가지 않는다. "
         "외부 API 툴 5종과 로컬 서버 API 툴(RAG·일정)을 `kind` 로 구분한다.",
         ["f3002_f3007_tools.png"],
         [(B + "tools/base.py", "Tool.run", 30), (B + "tools/registry.py", "_TOOLS", 14)]),
        ("F3002", "후보 조회 Tool",
         "`get_dark_windows` (한국천문연구원 출몰시각): 밤마다 천문박명 사이의 어두운 시간과 달이 떠 있는 시간을 빼서 관측 가능한 시간 창(후보)을 만든다. "
         "날짜를 주지 않으면 오늘부터 3밤을 기본값으로 쓰고 그 사실을 `meta.defaulted` 로 밝힌다. 유성우처럼 날짜가 정해지는 요청은 "
         "`get_astro_events` (천문현상)로 극대일 밤을 보충한다.",
         [], [(B + "tools/dark_windows.py", "run", 30)]),
        ("F3003", "상세정보 조회 Tool",
         "`get_sky_forecast` (기상청 단기예보): 관측지 좌표를 격자로 바꿔 밤 18~07시의 하늘 상태(SKY)·강수(PTY/POP)를 시간별로 준다. "
         "예보 범위 밖이면 값을 지어내지 않고 `NO_FORECAST` 로 실패해 판단을 '날씨 미확인'으로 남기고, 일부만 있으면 추정으로 표시한다.",
         [], [(B + "tools/sky_forecast.py", "run", 32)]),
        ("F3004", "보조 정보 검색 Tool",
         "`search_observation_sites` (카카오 로컬): 관측지 이름·주소·좌표·링크·직선거리. `get_drive_time` (카카오모빌리티 미래 운행): "
         "'그 시각 출발' 기준 이동 시간. 결과가 없으면 `NO_RESULT` / `NO_ROUTE`.",
         [], [(B + "tools/sites.py", "run", 28), (B + "tools/drive_time.py", "run", 24)]),
    ]),
    ("메인 Agent (F3005 ~ F3011)", [
        ("F3005", "사용자 요청 분석",
         "LLM 이 의도(PLAN/FACT/SAVE/CALENDAR/CHAT)와 조건을 JSON 으로 뽑고, 규칙(`sanitize`)이 형식을 검사한다. 조건은 기준(밤·출발지)·"
         "선호(관측지·지역·목표·거리)·제약(출발·귀가·체류·최소 관측)으로 나누고, 말하지 않은 값은 비워 둔다. 계산의 시작점이 없으면 Tool 을 부르기 전에 되묻는다.",
         ["f3005_f3006_analyze_plan.png"],
         [(B + "agent/nodes/analyze.py", "analyze", 40)]),
        ("F3006", "작업 계획 수립",
         "LLM 이 Tool 설명만 보고 필요한 Tool 과 순서를 고르고, 규칙(`validate_plan`)이 의존성·불필요 Tool 을 바로잡는다 (예: 출발지가 없으면 이동 시간 제외). "
         "바로잡은 내용은 `plan_corrected` 이벤트로 남는다. 인사·사용법처럼 Tool 이 필요 없는 요청은 계획 단계를 건너뛴다.",
         [], [(B + "agent/nodes/plan.py", "validate_plan", 40)]),
        ("F3007", "Tool 호출 및 결과 통합",
         "LLM 없이 계획대로 실행한다. 관측지 좌표 → 출몰시각·예보·길찾기 입력, 천문현상 날짜 → 밤 날짜처럼 앞 결과가 다음 Tool 의 입력이 된다. "
         "관측지별 작업은 병렬로 하고, Tool 하나가 실패해도 사유를 기록하고 나머지를 진행한다 (키 누락처럼 다시 해도 같은 실패만 즉시 중단).",
         ["f3002_f3007_tools.png"],
         [(B + "agent/nodes/execute.py", "_site_work", 45)]),
        ("F3008", "제약 적합성 판단",
         "계산식: **달 없는 어두운 시간 ∩ [도착, 철수 시한] ∩ (맑음/구름많음 시간) − 다른 일정** 에서 가장 긴 연속 구간이 최소 관측 시간 이상인가. "
         "철수 시한은 귀가 시각에서 실측 귀가 이동 시간을 빼서 역산한다. 광공해·운영 시간처럼 API 로 확인할 수 없는 값은 만들지 않고 직선거리 기준으로 대신해 밝힌다.",
         ["f3008_card_basis.png"],
         [(B + "domain/judge.py", "judge", 60)]),
        ("F3009", "재계획",
         "충족 후보가 0개일 때만, 불충족의 주된 원인(달빛·이동 시간·어둠 부족·날씨·일정)에 맞는 전략을 규칙으로 고른다 "
         "(다른 날짜 / 더 가까운 관측지 / 목표 낮추기). 사용자가 말한 값은 바꾸지 않고, 이미 조회한 결과는 `tool_reused` 로 다시 쓰며, 상한(3회)에 닿으면 사유와 함께 멈춘다.",
         ["f3009_replan.png"],
         [(B + "agent/nodes/judge.py", "STRATEGIES", 10), (B + "agent/nodes/judge.py", "judge_node", 30)]),
        ("F3010", "대화 맥락 유지",
         "조건·직전 후보 요약(번호)·이미 본 관측지·최근 대화만 보관하고 Tool 원본 응답은 보관하지 않는다. 후속 요청에서는 바뀐 조건만 덮어쓴다 "
         "(\"귀가는 1시로\" → 출발지·날짜 유지). 맥락은 대화 저장소에도 남아 서버를 다시 켜도 이어진다.",
         ["f3010_context.png"],
         [(B + "agent/conditions.py", "merge", 20), (B + "agent/memory.py", "summarize_candidate", 20)]),
        ("F3011", "최종 응답 생성",
         "LLM 에는 계산 결과 JSON 만 주고 숫자는 그대로 쓰게 한다. 추천·근거(출처)·제외 후보와 사유·판단 기준·재계획 이력을 함께 제시하고, "
         "추천 후보 이름이 응답에 빠지면 LLM 응답을 버리고 규칙 템플릿으로 대체한다(`llm_output_rejected`). 화면의 후보 카드는 계산 결과에서 직접 그린다.",
         ["f3011_answer.png", "f3011_excluded.png"],
         [(B + "agent/nodes/respond.py", "re:    # PLAN\n", 24)]),
    ]),
    ("로깅 (F3012 ~ F3014)", [
        ("F3012", "실행 이벤트 발행",
         "노드 진입·종료(`traced`), Tool 요청·응답·소요 시간(`call_tool`), LLM 판단과 이유(`llm_decision`)를 이벤트로 발행한다. "
         "발행자는 이벤트 버스만 알고 누가 구독하는지 모르며, 구독자 예외는 버스가 삼킨다.",
         [], [(B + "events/bus.py", "RunEmitter.emit", 22), (B + "events/bus.py", "EventBus.publish", 9)]),
        ("F3013", "실행 로그 저장",
         "로깅 서브 Agent 가 버스를 구독해 받은 이벤트를 그대로(요약·LLM 없이) 세션 단위로 발생 순서대로 저장한다. 저장에 실패해도 대화는 계속된다.",
         ["f3013_raw_events.png"],
         [(B + "logging_agent/agent.py", "LoggingAgent.on_event", 25)]),
        ("F3014", "실행 로그 조회 및 삭제",
         "세션 목록 · 실행 순서대로의 상세 · 삭제(세션별·전체)만 제공하고 수정 API 는 두지 않는다 (PUT/PATCH 405).",
         ["../03_logs.png"], [(B + "api/logs.py", "get_log", 8), (B + "api/logs.py", "delete_log", 6)]),
    ]),
    ("계획 관리 (F3015 ~ F3016)", [
        ("F3015", "계획 저장 및 조회",
         "관측지·밤 날짜·관측 시작/끝·출발·귀가·판단 근거·생성 일시를 저장한다. 같은 밤에 시간이 겹치는 계획이 있으면 저장은 하되 겹치는 계획을 응답에 함께 돌려준다.",
         ["f3015_overlap.png"],
         [(B + "storage/plans.py", "find_overlaps", 20), (B + "storage/plans.py", "create", 18)]),
        ("F3016", "계획 수정 및 삭제",
         "핵심 값(시간·관측지·메모)을 수정하면 겹침을 다시 확인하고, 삭제는 확인 대화 상자를 거친다. 결과는 목록에 바로 반영된다.",
         ["f3016_edit.png", "f3016_delete.png"],
         [(B + "storage/plans.py", "update", 22)]),
    ]),
    ("서버 · 화면 (F3017 ~ F3019)", [
        ("F3017", "백엔드 API 서버",
         "FastAPI 로 대화(`/api/chat`, SSE `/api/chat/stream`) · 계획(`/api/plans`) · 실행 로그(`/api/logs`)를 다른 경로로 나누고, 요청·응답을 Pydantic 모델로 정의했다.",
         ["../04_api_docs.png"],
         [(B + "api/chat.py", "chat_stream", 40)]),
        ("F3018", "프론트엔드 화면",
         "HTML/CSS/JavaScript 로 플래너(대화) · 내 계획 · 실행 기록 화면을 만들고 모두 백엔드 API 를 호출해 표시한다.",
         ["../01_chat_result.png", "../02_plans.png"], []),
        ("F3019", "실행 과정 및 상태 표시",
         "SSE 로 받은 이벤트를 실행 순서대로 단계 표시줄·타임라인에 그린다. 재계획 지점은 주황색으로 구분하고, 처리 중에는 진행 중인 단계와 Tool 을 보여 준다. "
         "Tool 실패와 API 키 누락은 사용자용 안내로 바꿔 표시한다(키 값·오류 상세는 노출하지 않음).",
         ["f3019_processing.png", "../05_api_key_missing.png", "../06_tool_failure_no_forecast.png"],
         [("frontend/js/timeline.js", "re:      case \"replan\":", 6)]),
    ]),
    ("심화 (F3020 ~ F3023)", [
        ("F3020", "이상 징후 판단",
         "로깅 Agent 가 실행 로그를 규칙으로 판정한다(같은 Tool·같은 입력 반복, 재계획 과다, 계획에 없던 호출, 응답 없는 호출, 응답 불일치). "
         "근거 이벤트가 없으면 '판정 불가'. 경고가 있는 실행에만 LLM 이 원인을 진단해 판정과 따로 저장하고, 메인 Agent 는 다음 요청에서 직전 판정을 참조한다.",
         ["f3020_logs_warning.png"],
         [(B + "logging_agent/evaluator.py", "evaluate", 45)]),
        ("F3021", "Planner · Worker 구조",
         "`AGENT_MODE=planner_worker`. Planner 는 요청을 작업 목록으로 나누며 사용자 조건으로 채운 인자를 고정 인자로 표시한다. Worker 는 평소 LLM 없이 수행하고, "
         "인자를 고치면 결과가 달라질 수 있는 실패에서만 LLM 으로 재시도·건너뜀·계획 변경 요청을 판단한다(고정 인자는 못 바꿈). 수행 결과는 로깅 Agent 가 검증하고, "
         "이상이면 Planner 가 작업 목록을 다시 짠다.",
         ["f3021_planner_worker.png"],
         [(B + "agent/nodes/planner.py", "make_tasks", 34), (B + "agent/nodes/worker_llm.py", "recover", 40)]),
        ("F3022", "RAG 검색 Tool",
         "한국어 위키백과 관측 문서 45개를 Chroma 에 색인하고, 외부 API 로 확인할 수 없는 지식 질문에서 Agent 가 `search_astro_guide` 를 고른다. "
         "근거 문서 제목·링크는 시스템이 응답에 붙이고, 색인이 없으면 `NO_INDEX`.",
         ["f3022_rag.png"],
         [(B + "tools/astro_guide.py", "run", 16)]),
        ("F3023", "캘린더 연동 Tool",
         "일정 조회·등록 Tool. 등록은 계획 식별자(plan_id)만 입력으로 받고 제목·시각은 저장소에서 읽는다. 로컬 구현체로 먼저 동작을 확인한 뒤 Google Calendar 로 교체했고, "
         "조회한 그 밤의 일정은 관측 가능 시간에서 빼서 제약 판단에 반영한다.",
         ["f3023_calendar.png", "f3023_schedule.png"],
         [(B + "tools/schedule.py", "register_calendar", 24), (B + "agent/nodes/judge.py", "_busy_blocks", 14)]),
    ]),
    ("확장 (X3001 ~ X3006)", [
        ("X3001", "볼거리 계산 Tool",
         "PyEphem 으로 관측 구간에 높이 뜨는 행성·성단·별자리·밝은 별과 가장 높은 시각·방향·고도를 계산한다(외부 호출 없음). 판단 뒤 `targets` 단계에서 추천 후보에만 붙인다.",
         ["../07_tonight_sky.png", "../08_sky_guide.png"],
         [(B + "agent/nodes/targets.py", "targets", 22)]),
        ("X3003", "일정 짜기",
         "출발지 → 들를 곳 → 관측지 → 들를 곳 → 귀가지. 관측 시작에 도착하도록 거꾸로, 철수 뒤는 앞으로, 구간마다 그 시각 출발 이동 시간으로 시간표를 계산한다.",
         ["x3003_trip.png"],
         [(B + "api/trips.py", "plan_trip", 30)]),
        ("X3005", "볼거리 · 천문대 · 밤하늘 페이지",
         "하늘 시뮬레이터는 하늘 밝기(광공해 단계) · 달빛 · 박명으로 맨눈 한계 등급을 계산하고, 지평선 쪽 대기 감쇠를 더해 그보다 어두운 별은 그리지 않는다. "
         "구름은 기상청 시간별 예보로 덮는다.",
         ["../09_sky_simulator.png", "../10_guide_page.png", "../11_observatories.png", "../12_sky_page.png"],
         [("frontend/js/sim.js", "re:  // 맨눈 한계 등급", 8)]),
    ]),
]


def _find(tree: ast.AST, name: str):
    parts = name.split(".")
    nodes = tree.body
    found = None
    for p in parts:
        found = next((n for n in nodes if (isinstance(n, (ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef)) and n.name == p)
                      or (isinstance(n, (ast.Assign, ast.AnnAssign)) and any(getattr(t, "id", None) == p
                                                                               for t in (n.targets if isinstance(n, ast.Assign) else [n.target])))), None)
        if found is None:
            return None
        nodes = getattr(found, "body", [])
    return found


def excerpt(path: str, sym: str, max_lines: int) -> tuple[str, int, int]:
    src = (ROOT / path).read_text(encoding="utf-8-sig")
    lines = src.splitlines()
    if sym.startswith("re:"):
        key = sym[3:]
        start = next(i for i, l in enumerate(lines) if l.startswith(key.rstrip("\n")) or key.strip() == l.strip()) + 1
        end = min(len(lines), start + max_lines - 1)
    else:
        node = _find(ast.parse(src), sym)
        if node is None:
            raise KeyError(f"{path}: {sym} 없음")
        start = (node.decorator_list[0].lineno if getattr(node, "decorator_list", None) else node.lineno)
        end = node.end_lineno
    body = lines[start - 1:end]
    cut = len(body) > max_lines
    body = body[:max_lines]
    # 공통 들여쓰기 제거
    ind = min((len(l) - len(l.lstrip()) for l in body if l.strip()), default=0)
    text = "\n".join(l[ind:] for l in body)
    if cut:
        text += "\n    # … (이하 생략 — 전체는 링크)"
    return text, start, min(end, start + max_lines - 1)


def main():
    out = ["# 요구사항별 구현",
           "",
           "> 요구사항마다 **어떻게 구현했는지 · 어느 소스에 있는지 · 화면에서 어떻게 보이는지**를 정리했다. 코드는 실제 소스에서 그대로 잘라 온 것이고",
           "> (`python scripts/gen_impl_doc.py` 로 다시 생성), 화면은 실제 요청을 보내 찍었다 (`scripts/capture_req_screens.py`).",
           "> 요구사항 표·검증 결과는 [requirements.md](requirements.md) · [verification/README.md](verification/README.md).",
           ""]
    toc = []
    body = []
    for group, items in SPEC:
        body += [f"## {group}", ""]
        for rid, name, how, shots, codes in items:
            anchor = f"{rid.lower()}"
            toc.append(f"[{rid} {name}](#{anchor})")
            body += [f'<a id="{anchor}"></a>', f"### {rid} {name}", "", how, ""]
            files = list(dict.fromkeys(c[0] for c in codes))
            if files:
                body += ["**소스**: " + " · ".join(f"[`{f.replace('backend/app/', '')}`](../{f})" for f in files), ""]
            for s in shots:
                p = f"screenshots/req/{s}" if not s.startswith("../") else f"screenshots/{s[3:]}"
                body += [f'<img src="{p}" alt="{rid} 화면" width="{560 if "req/" in p and not s.startswith("f3019") else 760}">', ""]
            for path, sym, n in codes:
                code, a, b = excerpt(path, sym, n)
                lang = "javascript" if path.endswith(".js") else "python"
                label = sym[3:].strip() if sym.startswith("re:") else sym
                body += [f"<sub>[`{path.replace('backend/app/', '')}` L{a}–{b}](../{path}#L{a}-{b}) · `{label}`</sub>", "",
                         f"```{lang}", code, "```", ""]
    out += ["**목차** · " + " · ".join(toc), ""] + body
    OUT.write_text("\n".join(out), encoding="utf-8")
    print(f"{OUT.relative_to(ROOT)} 생성 ({sum(len(i) for _, i in SPEC)}개 요구사항)")


if __name__ == "__main__":
    main()
