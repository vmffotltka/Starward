"""Tool 공통 정의 (F3001).

- 모든 Tool 은 같은 형식으로 답한다.
    성공: {"ok": True,  "data": {...}, "meta": {...}}
    실패: {"ok": False, "error": {"code": "...", "message": "..."}, "meta": {...}}
- Tool 함수 안에서는 ToolError 를 던지고, Tool.run() 이 실패 응답으로 바꾼다.
  어떤 예외도 Tool 밖으로 나가지 않는다.
"""
from __future__ import annotations

import time
from dataclasses import dataclass, field
from typing import Any, Callable, Literal

from pydantic import BaseModel, ValidationError

# 실패 코드 -> 재계획으로 바뀔 여지가 있는가 (planning.md 2.3)
FAILURE_CODES: dict[str, dict[str, Any]] = {
    "NO_API_KEY":    {"replannable": False, "desc": "API 키가 설정되지 않음"},
    "AUTH_ERROR":    {"replannable": False, "desc": "API 키 인증 실패"},
    "RATE_LIMIT":    {"replannable": False, "desc": "호출 한도 초과"},
    "INVALID_INPUT": {"replannable": False, "desc": "입력 형식·범위 오류"},
    "MISSING_ARG":   {"replannable": False, "desc": "필수 입력 누락"},
    "NO_RESULT":     {"replannable": True,  "desc": "조회 결과 없음"},
    "NO_FORECAST":   {"replannable": False, "desc": "예보 범위 밖"},
    "NO_ROUTE":      {"replannable": True,  "desc": "경로 없음"},
    "NO_INDEX":      {"replannable": False, "desc": "RAG 색인 없음"},
    "NO_CALENDAR_AUTH": {"replannable": False, "desc": "캘린더 계정 연결 필요"},
    "NETWORK_ERROR": {"replannable": False, "desc": "네트워크 오류"},
    "API_ERROR":     {"replannable": False, "desc": "외부 API 기타 오류"},
}


class ToolError(Exception):
    def __init__(self, code: str, message: str, **meta: Any):
        super().__init__(message)
        self.code = code
        self.message = message
        self.meta = meta


def ok(data: Any, **meta: Any) -> dict:
    return {"ok": True, "data": data, "meta": meta}


def fail(code: str, message: str, **meta: Any) -> dict:
    return {"ok": False, "error": {"code": code, "message": message}, "meta": meta}


@dataclass
class CallStats:
    """한 번의 Tool 실행 동안 외부 API 호출 수와 캐시 재사용 수."""
    api_calls: int = 0
    cache_hits: int = 0


@dataclass
class Tool:
    name: str
    description: str                       # Agent 가 보는 설명: "언제 쓰는가"
    kind: Literal["external", "local"]     # 외부 API 툴 / 로컬 서버 API 툴
    args_model: type[BaseModel]
    func: Callable[[BaseModel, CallStats], dict]
    source: str = ""                       # 출처 (기관·API 이름)
    requirement: str = ""                  # 대응 요구사항 번호
    output_desc: str = ""                  # 출력 구조 설명 (Tool 정의서용)
    extra: dict = field(default_factory=dict)

    def run(self, args: dict | None = None) -> dict:
        stats = CallStats()
        t0 = time.perf_counter()
        try:
            parsed = self.args_model(**(args or {}))
        except ValidationError as e:
            missing = [".".join(str(p) for p in err["loc"]) for err in e.errors() if err["type"] == "missing"]
            if missing:   # 필수 인자 누락: 고칠 값이 없으므로 재시도 판단(LLM) 대상이 아님
                res = fail("MISSING_ARG", f"필수 입력 누락: {', '.join(missing)}")
            else:
                # 필드 단위 오류는 필드 이름, 여러 필드를 함께 보는 검사(예: 시작~끝 길이)는 그 검사 메시지
                fields = ", ".join(".".join(str(p) for p in err["loc"]) or err.get("msg", "").replace("Value error, ", "")
                                   for err in e.errors())
                res = fail("INVALID_INPUT", f"입력값 확인 필요: {fields}")
        else:
            try:
                res = self.func(parsed, stats)
            except ToolError as e:
                res = fail(e.code, e.message, **e.meta)
            except Exception as e:  # noqa: BLE001 - Tool 밖으로 예외를 내보내지 않는다
                res = fail("API_ERROR", f"처리 중 오류 ({type(e).__name__})")
        res.setdefault("meta", {})
        res["meta"].update({
            "tool": self.name,
            "source": self.source,
            "elapsed_ms": round((time.perf_counter() - t0) * 1000),
            "api_calls": stats.api_calls,
            "cache_hits": stats.cache_hits,
        })
        return res

    def spec(self) -> dict:
        """LLM 에 넘기는 형식 (OpenAI function calling). 이름·설명·입력 스키마만."""
        schema = self.args_model.model_json_schema()
        schema.pop("title", None)
        return {"type": "function", "function": {"name": self.name, "description": self.description, "parameters": schema}}
