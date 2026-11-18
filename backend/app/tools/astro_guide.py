"""F3022 RAG 검색 Tool (로컬 서버 API 툴) — 천체 관측 지식 Vector DB 검색."""
from __future__ import annotations

from pydantic import BaseModel, Field

from ..rag import store
from . import cache
from .base import CallStats, Tool, ToolError, ok


class Args(BaseModel):
    query: str = Field(..., min_length=2, max_length=200, description="찾을 내용 (사용자 질문 그대로 또는 핵심어)")
    k: int = Field(4, ge=1, le=8, description="가져올 근거 문단 수")


def run(a: Args, stats: CallStats) -> dict:
    col = store.collection()
    if col is None or col.count() == 0:
        raise ToolError("NO_INDEX", "아직 관측 지식 문서를 모으지 못했습니다 (색인 없음: scripts/build_rag_index.py 실행 필요)")
    try:
        vec = cache.get_or_fetch(("emb", a.query), lambda: store.embedder().embed_query(a.query), stats)
    except Exception as e:  # noqa: BLE001
        raise ToolError("API_ERROR", f"임베딩 생성 실패 ({type(e).__name__})")
    res = col.query(query_embeddings=[vec], n_results=a.k, include=["documents", "metadatas", "distances"])
    hits = []
    for doc, meta, dist in zip(res["documents"][0], res["metadatas"][0], res["distances"][0]):
        hits.append({"title": meta["title"], "url": meta["url"], "text": doc, "score": round(1 - dist, 3)})
    if not hits:
        raise ToolError("NO_RESULT", "관련 문서를 찾지 못했습니다")
    return ok({"query": a.query, "hits": hits}, source=f"{store.SOURCE} ({store.LICENSE})", index_size=col.count())


TOOL = Tool(
    name="search_astro_guide",
    description=(
        "외부 API 로 확인할 수 없는 천체·관측 지식을 물을 때 호출한다. 예: 유성우가 생기는 원리, 은하수·성운·행성 설명, "
        "광공해·박명·시상 같은 관측 조건의 뜻, 쌍안경·망원경·천체사진 등 관측 요령. 날짜별 시각·날씨·위치는 다른 Tool 을 쓴다."
    ),
    kind="local",
    args_model=Args,
    func=run,
    source="천체 관측 지식 Vector DB (한국어 위키백과, Chroma)",
    requirement="F3022",
    output_desc="hits[]: title, url, text(근거 문단), score; 색인 없으면 NO_INDEX",
)
