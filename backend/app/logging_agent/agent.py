"""로깅 서브 Agent (F3013).

- 이벤트 버스를 구독해 받은 이벤트를 즉시 세션 단위 실행 로그에 발생 순서대로 덧붙인다.
- 수집과 저장에 LLM 을 호출하지 않는다. 요약·가공 없이 발생한 사실을 그대로 남긴다.
- 저장에 실패해도 예외를 밖으로 내지 않는다 -> 메인 Agent 의 대화는 정상 동작.
"""
from __future__ import annotations

import sys
import threading

from ..events.bus import EventBus, bus as default_bus
from ..storage import runlogs


class LoggingAgent:
    def __init__(self, event_bus: EventBus | None = None):
        self.bus = event_bus or default_bus
        self._unsubscribe = None
        self.received = 0
        self.stored = 0
        self.failed = 0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._unsubscribe is not None

    def start(self) -> None:
        if not self.running:
            self._unsubscribe = self.bus.subscribe(self.on_event)

    def stop(self) -> None:
        if self._unsubscribe:
            self._unsubscribe()
            self._unsubscribe = None

    def on_event(self, event: dict) -> None:
        with self._lock:
            self.received += 1
        try:
            runlogs.append_event(event)
            with self._lock:
                self.stored += 1
        except Exception as e:  # noqa: BLE001 - 저장 실패가 대화를 막지 않는다
            with self._lock:
                self.failed += 1
            print(f"[logging-agent] 저장 실패: {type(e).__name__}", file=sys.stderr)

    def stats(self) -> dict:
        return {"running": self.running, "received": self.received, "stored": self.stored, "failed": self.failed}


logging_agent = LoggingAgent()
