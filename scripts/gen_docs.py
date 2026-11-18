"""Tool 정의서·API 명세서의 표 부분을 코드에서 자동 생성 (문서와 코드가 어긋나지 않게).

실행: python scripts/gen_docs.py
결과: docs/tool_spec.md, docs/api_spec.md 의 <!-- AUTO --> 구간 갱신
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(encoding="utf-8")

from app.main import app  # noqa: E402
from app.tools import registry  # noqa: E402
from app.tools.base import FAILURE_CODES  # noqa: E402

START, END = "<!-- AUTO:START -->", "<!-- AUTO:END -->"


def replace_auto(path: Path, body: str) -> None:
    text = path.read_text(encoding="utf-8")
    a, b = text.index(START) + len(START), text.index(END)
    path.write_text(text[:a] + "\n" + body.strip() + "\n" + text[b:], encoding="utf-8")


def _type(v: dict) -> str:
    # 마크다운 표 안에 들어가므로 '|' 대신 '/' 로 구분
    if "anyOf" in v:
        return " / ".join(_type(x) for x in v["anyOf"])
    if "enum" in v:
        return " / ".join(f'"{e}"' for e in v["enum"])
    t = v.get("type", "object" if "$ref" in v else "?")
    if t == "array":
        return f"{_type(v.get('items', {}))}[]"
    return t


def tool_doc() -> str:
    out = []
    for t in registry.REGISTRY.values():
        schema = t.args_model.model_json_schema()
        req = set(schema.get("required", []))
        out += [f"### `{t.name}` — {t.requirement} ({'외부 API 툴' if t.kind == 'external' else '로컬 서버 API 툴'})", "",
                f"- **설명 (Agent 가 보는 문구 = 언제 쓰는가)**: {t.description}",
                f"- **출처**: {t.source}",
                f"- **출력 (`data`)**: {t.output_desc}", "",
                "| 입력 | 타입 | 필수 | 기본값 | 설명 |", "|---|---|---|---|---|"]
        for k, v in schema.get("properties", {}).items():
            d = v.get("default", "")
            out.append(f"| `{k}` | {_type(v)} | {'O' if k in req else ''} | {json.dumps(d, ensure_ascii=False) if d != '' else ''} "
                       f"| {v.get('description', '')} |")
        out.append("")
    out += ["### 실패 코드 (모든 Tool 공통)", "", "| 코드 | 의미 | 재계획 대상 |", "|---|---|---|"]
    out += [f"| `{c}` | {v['desc']} | {'O' if v['replannable'] else 'X'} |" for c, v in FAILURE_CODES.items()]
    return "\n".join(out)


def api_doc() -> str:
    spec = app.openapi()
    out = ["| 메서드 | 경로 | 설명 | 요청 본문 | 응답 |", "|---|---|---|---|---|"]
    for path, ops in spec["paths"].items():
        for method, op in ops.items():
            body = op.get("requestBody", {}).get("content", {}).get("application/json", {}).get("schema", {})
            body_ref = body.get("$ref", "").split("/")[-1] or ("-" if not body else body.get("type", ""))
            resp = op.get("responses", {})
            ok_code = next((c for c in resp if c.startswith("2")), "200")
            rs = resp.get(ok_code, {}).get("content", {}).get("application/json", {}).get("schema", {})
            rs_ref = rs.get("$ref", "").split("/")[-1] or (f"{rs.get('items', {}).get('$ref', '').split('/')[-1]}[]"
                                                            if rs.get("type") == "array" else ("SSE" if "stream" in path else "object"))
            params = ", ".join(f"`{p['name']}`" for p in op.get("parameters", []) if p["in"] == "query")
            out.append(f"| {method.upper()} | `{path}`{' ?' + params if params else ''} | {op.get('summary', '')} "
                       f"| {body_ref} | {ok_code} {rs_ref} |")
    out += ["", "### 스키마", ""]
    for name, s in spec["components"]["schemas"].items():
        if name.startswith(("HTTPValidation", "ValidationError")):
            continue
        fields = ", ".join(f"`{k}`{'*' if k in s.get('required', []) else ''}: {_type(v)}" for k, v in s.get("properties", {}).items())
        out.append(f"- **{name}**: {fields}")
    return "\n".join(out)


if __name__ == "__main__":
    replace_auto(ROOT / "docs" / "tool_spec.md", tool_doc())
    replace_auto(ROOT / "docs" / "api_spec.md", api_doc())
    print("docs/tool_spec.md, docs/api_spec.md 갱신")
