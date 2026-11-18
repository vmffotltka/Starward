"""대화 요청 API."""
from __future__ import annotations

import json
import queue
import threading
import uuid

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from ..agent.graph import run_turn
from ..events.bus import bus, stream_bus
from .schemas import ChatRequest, ChatResponse

router = APIRouter(prefix="/chat", tags=["대화"])


@router.post("", response_model=ChatResponse, summary="대화 요청 (한 번에 응답)")
def chat(req: ChatRequest) -> dict:
    return run_turn(req.session_id, req.message)


@router.post("/stream", summary="대화 요청 (실행 이벤트를 SSE 로 실시간 전송, 마지막에 result)")
def chat_stream(req: ChatRequest) -> StreamingResponse:
    session_id = req.session_id or uuid.uuid4().hex[:12]
    q: queue.Queue = queue.Queue()

    def on_event(ev: dict) -> None:
        if ev["session_id"] == session_id:
            q.put(("trace", ev))

    def on_delta(d: dict) -> None:
        if d["session_id"] == session_id:
            q.put(("delta", {"kind": d["kind"], "text": d["text"]}))

    unsub_events = bus.subscribe(on_event)
    unsub_delta = stream_bus.subscribe(on_delta)

    def unsubscribe() -> None:
        unsub_events()
        unsub_delta()

    def worker() -> None:
        try:
            q.put(("result", run_turn(session_id, req.message)))
        except Exception:  # noqa: BLE001
            q.put(("error", {"message": "처리 중 오류가 발생했어요"}))
        finally:
            q.put(("done", None))

    threading.Thread(target=worker, daemon=True).start()

    def gen():
        try:
            yield f"event: session\ndata: {json.dumps({'session_id': session_id})}\n\n"
            while True:
                try:
                    kind, data = q.get(timeout=180)
                except queue.Empty:
                    yield "event: error\ndata: {\"message\": \"응답 시간이 초과되었어요\"}\n\n"
                    break
                if kind == "done":
                    break
                if kind == "result":
                    data = {**data, "trace": []}   # trace 는 이미 실시간으로 보냈으므로 생략
                yield f"event: {kind}\ndata: {json.dumps(data, ensure_ascii=False, default=str)}\n\n"
        finally:
            unsubscribe()

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})
