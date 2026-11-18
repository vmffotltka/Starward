"""SSAFY GMS(OpenAI 호환)로 LLM 호출. 모든 호출은 llm_call 이벤트로 남긴다."""
from __future__ import annotations

import json
import os
import time

from langchain_core.messages import HumanMessage, SystemMessage

from ..config import env_str
from ..events.bus import RunEmitter


class LLMError(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(message)
        self.code = code
        self.message = message


def model_name() -> str:
    return env_str("LLM_MODEL", "gpt-4.1-mini")


def _client(json_mode: bool):
    key = os.getenv("GMS_KEY")
    if not key:
        raise LLMError("NO_API_KEY", "LLM(GMS) API 키가 설정되지 않았습니다")
    from langchain_openai import ChatOpenAI

    llm = ChatOpenAI(
        model=model_name(),
        api_key=key,
        base_url=env_str("GMS_BASE_URL", "https://gms.ssafy.io/gmsapi/api.openai.com/v1"),
        temperature=0,
        timeout=40,
        max_retries=1,
    )
    return llm.bind(response_format={"type": "json_object"}) if json_mode else llm


def _invoke(system: str, user: str, emitter: RunEmitter | None, node: str, purpose: str, json_mode: bool) -> str:
    t0 = time.perf_counter()
    ok, code = True, None
    try:
        msg = _client(json_mode).invoke([SystemMessage(content=system), HumanMessage(content=user)])
        return str(msg.content)
    except LLMError as e:
        ok, code = False, e.code
        raise
    except Exception as e:  # noqa: BLE001
        ok = False
        text = f"{type(e).__name__} {e}"
        code = "AUTH_ERROR" if ("401" in text or "Authentication" in text) else "API_ERROR"
        raise LLMError(code, "LLM 호출에 실패했습니다" + (" (인증 오류)" if code == "AUTH_ERROR" else ""))
    finally:
        if emitter:
            emitter.emit("llm_call", node, purpose=purpose, model=model_name(), ok=ok, error_code=code,
                         elapsed_ms=round((time.perf_counter() - t0) * 1000))


def chat_json(system: str, user: str, emitter: RunEmitter | None = None, node: str = "", purpose: str = "") -> dict:
    text = _invoke(system, user, emitter, node, purpose, json_mode=True)
    try:
        data = json.loads(text)
    except ValueError:
        raise LLMError("API_ERROR", "LLM 응답을 JSON 으로 해석할 수 없습니다")
    if not isinstance(data, dict):
        raise LLMError("API_ERROR", "LLM 응답 형식이 올바르지 않습니다")
    return data


def chat_text(system: str, user: str, emitter: RunEmitter | None = None, node: str = "", purpose: str = "",
              stream: bool = False) -> str:
    if not stream or emitter is None:
        return _invoke(system, user, emitter, node, purpose, json_mode=False).strip()
    return _stream(system, user, emitter, node, purpose).strip()


def _stream(system: str, user: str, emitter: RunEmitter, node: str, purpose: str) -> str:
    """답변을 조각 단위로 받아 화면에 바로 흘린다 (emitter.delta). 결과 문자열은 다 모은 전체."""
    t0 = time.perf_counter()
    ok, code, parts = True, None, []
    try:
        for chunk in _client(False).stream([SystemMessage(content=system), HumanMessage(content=user)]):
            text = chunk.content if isinstance(chunk.content, str) else ""
            if text:
                parts.append(text)
                emitter.delta(text)
        return "".join(parts)
    except LLMError as e:
        ok, code = False, e.code
        raise
    except Exception as e:  # noqa: BLE001
        ok = False
        text = f"{type(e).__name__} {e}"
        code = "AUTH_ERROR" if ("401" in text or "Authentication" in text) else "API_ERROR"
        raise LLMError(code, "LLM 호출에 실패했습니다" + (" (인증 오류)" if code == "AUTH_ERROR" else ""))
    finally:
        emitter.emit("llm_call", node, purpose=purpose, model=model_name(), ok=ok, error_code=code,
                     elapsed_ms=round((time.perf_counter() - t0) * 1000), streamed=True)
