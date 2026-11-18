"""실행 이벤트 발행·구독 (F3012).

- 메인 Agent 는 RunEmitter.emit() 만 호출한다. 누가 구독하는지 모른다.
- 구독자(로깅 Agent 등)에서 예외가 나도 발행자에게 전파되지 않는다.
  -> 로깅 Agent 가 멈추거나 연결되지 않아도 메인 Agent 는 정상 동작한다.
"""
from __future__ import annotations

import itertools
import threading
import uuid
from datetime import datetime
from typing import Any, Callable

from ..config import now_kst

Subscriber = Callable[[dict], None]


class EventBus:
    def __init__(self) -> None:
        self._subs: list[Subscriber] = []
        self._lock = threading.Lock()

    def subscribe(self, fn: Subscriber) -> Callable[[], None]:
        with self._lock:
            self._subs.append(fn)
        return lambda: self.unsubscribe(fn)

    def unsubscribe(self, fn: Subscriber) -> None:
        with self._lock:
            if fn in self._subs:
                self._subs.remove(fn)

    def subscriber_count(self) -> int:
        return len(self._subs)

    def publish(self, event: dict) -> None:
        with self._lock:
            subs = list(self._subs)
        for fn in subs:
            try:
                fn(event)
            except Exception:  # noqa: BLE001 - 구독자 실패는 발행자와 무관
                pass


bus = EventBus()
# 답변 문장 조각(스트리밍)은 실행 기록이 아니라 화면 표시용이라 따로 흘린다 (로깅 Agent 는 구독하지 않음)
stream_bus = EventBus()


class RunEmitter:
    """요청 1건(run) 동안의 이벤트 발행기. 발행한 이벤트는 trace 에도 남겨 응답과 함께 돌려준다."""

    def __init__(self, session_id: str, run_id: str | None = None, event_bus: EventBus | None = None):
        self.session_id = session_id
        self.run_id = run_id or uuid.uuid4().hex[:12]
        self.bus = event_bus or bus
        self.trace: list[dict] = []
        self.llm_calls = 0
        self.tool_calls = 0
        self._seq = itertools.count(1)
        self._lock = threading.Lock()
        self.started_at = now_kst()

    def emit(self, type_: str, node: str | None = None, **payload: Any) -> dict:
        with self._lock:
            seq = next(self._seq)
            if type_ == "tool_call":
                self.tool_calls += 1
            elif type_ == "llm_call":
                self.llm_calls += 1
        ev = {
            "event_id": uuid.uuid4().hex,
            "session_id": self.session_id,
            "run_id": self.run_id,
            "seq": seq,
            "ts": datetime.now().isoformat(timespec="milliseconds"),
            "type": type_,
            "node": node,
            "payload": payload,
        }
        with self._lock:
            self.trace.append(ev)
        self.bus.publish(ev)
        return ev

    def delta(self, text: str, kind: str = "reply") -> None:
        """LLM 이 쓰는 중인 답변 조각. trace·실행 로그에는 남기지 않는다."""
        stream_bus.publish({"session_id": self.session_id, "run_id": self.run_id, "kind": kind, "text": text})
