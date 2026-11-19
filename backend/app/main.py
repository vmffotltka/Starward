"""FastAPI 백엔드 서버 (F3017).

실행:  uvicorn app.main:app --app-dir backend --port 8000
문서:  http://localhost:8000/docs
"""
from __future__ import annotations

import os
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse

from .agent.llm import model_name
from .api import chat, conversations, logs, maps, plans, schedule, sky, trips
from .api.schemas import Health
from .config import API_KEY_NAMES, env_str, key_status
from .logging_agent.agent import logging_agent
from .tools import registry


@asynccontextmanager
async def lifespan(app: FastAPI):
    if os.getenv("LOGGING_AGENT", "on").lower() != "off":
        logging_agent.start()
    yield
    logging_agent.stop()


app = FastAPI(
    title="별마중 (Starward) — 천체 관측 플래너 API",
    description="달 없는 어두운 시간 × 맑은 하늘 × 이동 시간을 계산해 별 관측 계획을 추천하는 Agent 서비스",
    version="1.0.0",
    lifespan=lifespan,
)
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])

app.include_router(chat.router, prefix="/api")
app.include_router(plans.router, prefix="/api")
app.include_router(logs.router, prefix="/api")
app.include_router(schedule.router, prefix="/api")
app.include_router(sky.router, prefix="/api")
app.include_router(maps.router, prefix="/api")
app.include_router(conversations.router, prefix="/api")
app.include_router(trips.router, prefix="/api")


@app.get("/api/health", response_model=Health, tags=["상태"], summary="서버 상태와 API 키 설정 여부 (값은 노출 안 함)")
def health() -> dict:
    keys = key_status()
    missing = [f"{k} ({API_KEY_NAMES[k]})" for k, v in keys.items() if not v]
    return {"ok": not missing, "keys": keys, "missing_keys": missing, "model": model_name(),
            "agent_mode": env_str("AGENT_MODE", "single"), "logging_agent": logging_agent.stats()}


@app.get("/api/tools", tags=["상태"], summary="등록된 Tool 명세 (이름·설명·입력 스키마)")
def tools() -> list[dict]:
    return registry.describe()


@app.exception_handler(RequestValidationError)
async def validation_handler(request: Request, exc: RequestValidationError):
    fields = [".".join(str(p) for p in e["loc"][1:]) for e in exc.errors()]
    return JSONResponse(status_code=422, content={"detail": f"입력값을 확인해 주세요: {', '.join(fields)}"})


@app.exception_handler(Exception)
async def unhandled(request: Request, exc: Exception):
    # 오류 상세(스택, 키)는 화면에 내보내지 않는다 (NF3002)
    return JSONResponse(status_code=500, content={"detail": "서버 내부 오류가 발생했어요"})
