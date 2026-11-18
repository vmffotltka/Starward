"""Tool 레지스트리 (F3001). Agent 에는 이름·설명·입력 스키마만 넘긴다.

새 Tool 추가 방법: Tool 객체를 만든 모듈에서 TOOL 을 정의하고 아래 _TOOLS 에 넣는다.
로컬 서버 API 툴(심화)은 kind="local" 로 등록한다.
"""
from __future__ import annotations

from .base import Tool
from . import astro_events, astro_guide, dark_windows, drive_time, schedule, sites, sky_forecast, sky_targets

_TOOLS: list[Tool] = [
    # 외부 API 툴 (필수)
    sites.TOOL,
    dark_windows.TOOL,
    astro_events.TOOL,
    sky_forecast.TOOL,
    drive_time.TOOL,
    # 로컬 서버 API 툴 (심화)
    astro_guide.TOOL,
    sky_targets.TOOL,
    schedule.SCHEDULE_TOOL,
    schedule.REGISTER_TOOL,
]

REGISTRY: dict[str, Tool] = {t.name: t for t in _TOOLS}


def register(tool: Tool) -> None:
    if tool.name in REGISTRY:
        raise ValueError(f"이미 등록된 Tool: {tool.name}")
    REGISTRY[tool.name] = tool


def get(name: str) -> Tool | None:
    return REGISTRY.get(name)


def call(name: str, args: dict | None = None) -> dict:
    tool = REGISTRY.get(name)
    if tool is None:
        return {"ok": False, "error": {"code": "INVALID_INPUT", "message": f"등록되지 않은 Tool: {name}"}, "meta": {"tool": name}}
    return tool.run(args)


def specs(kind: str | None = None) -> list[dict]:
    return [t.spec() for t in REGISTRY.values() if kind is None or t.kind == kind]


def describe() -> list[dict]:
    """Tool 정의서·검증 출력용 요약."""
    out = []
    for t in REGISTRY.values():
        schema = t.args_model.model_json_schema()
        out.append({
            "name": t.name,
            "kind": t.kind,
            "requirement": t.requirement,
            "source": t.source,
            "description": t.description,
            "inputs": {k: {"type": v.get("type") or [x.get("type") for x in v.get("anyOf", [])],
                           "required": k in schema.get("required", []),
                           "description": v.get("description")}
                       for k, v in schema.get("properties", {}).items()},
            "output": t.output_desc,
        })
    return out
