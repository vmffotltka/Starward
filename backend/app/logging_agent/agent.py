"""로깅 서브 Agent (F3013, F3020).

- 수집·저장 (F3013): 이벤트 버스를 구독해 받은 이벤트를 즉시 세션 단위 실행 로그에 발생 순서대로 덧붙인다.
  LLM 을 호출하지 않고, 요약·가공 없이 발생한 사실을 그대로 남긴다. 저장 실패는 대화를 막지 않는다.
- 평가 (F3020): 실행이 끝나면(run_end) 저장된 로그로 규칙 판정을 하고, 경고가 있을 때만 LLM 으로 원인을 진단한다.
  평가는 별도 스레드에서 돌아 메인 Agent 의 응답을 늦추지 않는다.
"""
from __future__ import annotations

import sys
import threading
from concurrent.futures import ThreadPoolExecutor

from ..config import env_int, env_str
from ..events.bus import EventBus, bus as default_bus
from ..storage import evaluations, runlogs
from . import evaluator


class LoggingAgent:
    def __init__(self, event_bus: EventBus | None = None):
        self.bus = event_bus or default_bus
        self._unsubscribe = None
        self.received = 0
        self.stored = 0
        self.failed = 0
        self.evaluated = 0
        self.diagnosed = 0
        self._lock = threading.Lock()
        self._pool = ThreadPoolExecutor(max_workers=1, thread_name_prefix="logging-eval")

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

    # ------------------------------------------------------------- 수집·저장 (LLM 없음)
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
            return
        if event["type"] == "run_end" and env_str("LOGGING_EVAL", "on") != "off":
            self._pool.submit(self._safe_evaluate, event["run_id"], event["session_id"])

    # ------------------------------------------------------------- 평가
    def _safe_evaluate(self, run_id: str, session_id: str) -> None:
        try:
            self.evaluate_run(run_id, session_id)
        except Exception as e:  # noqa: BLE001
            print(f"[logging-agent] 평가 실패: {type(e).__name__}", file=sys.stderr)

    def evaluate_run(self, run_id: str, session_id: str, diagnose: bool = True) -> dict:
        events = runlogs.get_run_events(run_id)
        result = evaluator.evaluate(events, env_int("MAX_REPLAN", 3))
        evaluations.save_verdict(run_id, session_id, result)
        with self._lock:
            self.evaluated += 1
        if diagnose and result["verdict"] == evaluator.VERDICT_WARN:   # 정상·판정 불가에는 LLM 을 부르지 않는다
            d = evaluator.diagnose(events, result)
            evaluations.save_diagnosis(run_id, d)
            with self._lock:
                self.diagnosed += 1
        return evaluations.get(run_id)

    def verify_live(self, events: list[dict]) -> dict:
        """Planner·Worker 구조(F3021)의 실행 중 검증. 규칙 판정만 하고 LLM 은 부르지 않는다."""
        return evaluator.evaluate(events, env_int("MAX_REPLAN", 3), partial=True)

    def stats(self) -> dict:
        return {"running": self.running, "received": self.received, "stored": self.stored, "failed": self.failed,
                "evaluated": self.evaluated, "diagnosed": self.diagnosed}


logging_agent = LoggingAgent()
