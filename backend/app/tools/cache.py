"""외부 API 응답 캐시. 재계획 때 이미 확보한 결과를 다시 부르지 않기 위해 사용 (F3009).

실패는 캐시하지 않는다 (fetch 가 예외를 던지면 저장하지 않음).
"""
from __future__ import annotations

import threading
import time
from typing import Any, Callable, Hashable

from .base import CallStats

_store: dict[Hashable, tuple[float, Any]] = {}
_lock = threading.Lock()
DEFAULT_TTL = 30 * 60


def get_or_fetch(key: Hashable, fetch: Callable[[], Any], stats: CallStats | None = None, ttl: int = DEFAULT_TTL) -> Any:
    now = time.time()
    with _lock:
        hit = _store.get(key)
        if hit and now - hit[0] < ttl:
            if stats:
                stats.cache_hits += 1
            return hit[1]
    if stats:
        stats.api_calls += 1
    value = fetch()
    with _lock:
        _store[key] = (now, value)
    return value


def clear() -> None:
    with _lock:
        _store.clear()
