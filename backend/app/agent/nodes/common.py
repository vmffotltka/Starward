"""노드 공통: 단계 진입·종료 이벤트, Tool 호출 이벤트, 설정값."""
from __future__ import annotations

import json
import sys
import threading
import time
from functools import wraps
from typing import Any, Callable

from langchain_core.runnables import RunnableConfig

from ...config import env_int
from ...events.bus import RunEmitter
from ...tools import registry

FATAL_CODES = {"NO_API_KEY", "AUTH_ERROR", "RATE_LIMIT"}   # 다시 해도 결과가 같다 -> 재계획하지 않고 바로 안내
MAX_SITES = 3
COORD_TOOLS = {"get_dark_windows", "get_sky_forecast", "get_drive_time", "get_sky_targets"}
TOOL_ORDER = ["search_astro_guide", "get_astro_events", "search_observation_sites", "get_dark_windows",
              "get_sky_forecast", "get_drive_time", "get_schedule", "get_sky_targets"]
TOOL_PURPOSE = {
    "search_astro_guide": "관측 지식 문서 검색 (RAG)",
    "get_sky_targets": "관측 시간대에 볼 수 있는 행성·별자리·성단 계산",
    "get_schedule": "그 밤의 내 일정 확인",
    "get_astro_events": "천문현상(유성우 등) 날짜 확인",
    "search_observation_sites": "관측지 후보 찾기",
    "get_dark_windows": "밤마다 달 없는 어두운 시간 계산",
    "get_sky_forecast": "밤 시간대 구름·강수 확인",
    "get_drive_time": "철수 시각 출발 기준 귀가 이동 시간",
}


def max_replan() -> int:
    return env_int("MAX_REPLAN", 3)


def min_observe_default() -> int:
    return env_int("MIN_OBSERVE_MIN", 60)


def dark_min_km() -> int:
    return env_int("DARK_SKY_MIN_KM", 30)


def get_emitter(config: RunnableConfig) -> RunEmitter:
    return config["configurable"]["emitter"]


def _summary(update: dict) -> dict:
    s: dict[str, Any] = {}
    for k in ("intent", "status", "missing", "need_replan", "replan_count", "stop_reason", "plan_source"):
        if k in update and update[k] not in (None, [], ""):
            s[k] = update[k]
    if update.get("plan"):
        s["plan"] = [p["tool"] for p in update["plan"]]
    if "candidates" in update:
        c = update["candidates"]
        s["candidates"] = {st: sum(1 for x in c if x["status"] == st) for st in ("ok", "partial", "unknown_weather", "fail")}
    if update.get("fatal"):
        s["fatal"] = update["fatal"].get("code")
    return s


def traced(name: str) -> Callable:
    """노드 진입·종료를 이벤트로 남긴다. 노드 안 예외는 서비스 중단 대신 fatal 로 바꾼다."""
    def deco(fn: Callable) -> Callable:
        @wraps(fn)
        def wrapper(state: dict, config: RunnableConfig) -> dict:
            em = get_emitter(config)
            em.emit("node_start", name)
            t0 = time.perf_counter()
            try:
                update = fn(state, config, em) or {}
            except Exception as e:  # noqa: BLE001
                # 오류 상세는 서버 로그로만 남기고, 화면·실행 로그에는 종류만 (NF3002)
                print(f"[agent] {name} 노드 오류: {type(e).__name__}: {e}", file=sys.stderr)
                em.emit("node_error", name, error=type(e).__name__)
                update = {"fatal": {"code": "INTERNAL_ERROR", "message": "처리 중 내부 오류가 발생했습니다", "where": name}}
            em.emit("node_end", name, elapsed_ms=round((time.perf_counter() - t0) * 1000), summary=_summary(update))
            return update
        return wrapper
    return deco


_memo_lock = threading.Lock()


def memo_key(name: str, args: dict) -> str:
    return name + "|" + json.dumps(args, sort_keys=True, ensure_ascii=False, default=str)


def call_tool(em: RunEmitter, node: str, name: str, args: dict, round_: int | None = None,
              memo: dict | None = None, task_id: str | None = None) -> dict:
    """Tool 호출 요청과 응답, 소요 시간을 이벤트로 남긴다 (F3012).

    memo 를 주면 같은 실행 안에서 같은 Tool·같은 인자는 다시 호출하지 않고 이전 결과를 재사용한다 (F3009).
    """
    if memo is not None:
        key = memo_key(name, args)
        with _memo_lock:
            hit = memo.get(key)
        if hit is not None:
            em.emit("tool_reused", node, tool=name, args=args, round=round_, from_round=hit["round"], ok=hit["res"]["ok"],
                    task_id=task_id)
            return hit["res"]
    em.emit("tool_call", node, tool=name, args=args, round=round_, task_id=task_id)
    res = registry.call(name, args)
    if memo is not None:
        with _memo_lock:
            memo[memo_key(name, args)] = {"round": round_, "res": res}
    meta = res.get("meta", {})
    em.emit("tool_result", node, tool=name, round=round_, ok=res["ok"], task_id=task_id,
            error=res.get("error"), elapsed_ms=meta.get("elapsed_ms"),
            api_calls=meta.get("api_calls"), cache_hits=meta.get("cache_hits"),
            data=res.get("data"), meta={k: v for k, v in meta.items() if k not in ("tool",)})
    return res


def fatal_from(res: dict, source: str) -> dict | None:
    err = res.get("error") or {}
    if err.get("code") in FATAL_CODES:
        return {"code": err["code"], "message": err.get("message", ""), "source": source}
    return None
