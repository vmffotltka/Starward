"""천체 관측 지식 Vector DB (Chroma) — F3022.

문서: 한국어 위키백과 관측 관련 문서 (CC BY-SA 4.0), 임베딩: GMS text-embedding-3-small
"""
from __future__ import annotations

import os
from pathlib import Path

from ..config import ROOT, env_str

COLLECTION = "astro_guide"
SOURCE = "한국어 위키백과"
LICENSE = "CC BY-SA 4.0"


def rag_dir() -> Path:
    p = os.getenv("RAG_DIR")
    return Path(p) if p else ROOT / "data" / "chroma"


def embedder():
    from langchain_openai import OpenAIEmbeddings

    return OpenAIEmbeddings(
        model=env_str("EMBEDDING_MODEL", "text-embedding-3-small"),
        api_key=os.getenv("GMS_KEY"),
        base_url=env_str("GMS_BASE_URL", "https://gms.ssafy.io/gmsapi/api.openai.com/v1"),
        check_embedding_ctx_length=False,
    )


def client(create: bool = False):
    import chromadb
    from chromadb.config import Settings

    path = rag_dir()
    if not create and not path.exists():
        return None
    path.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(path), settings=Settings(anonymized_telemetry=False))


def collection(create: bool = False):
    c = client(create)
    if c is None:
        return None
    if create:
        return c.get_or_create_collection(COLLECTION, metadata={"hnsw:space": "cosine"})
    try:
        return c.get_collection(COLLECTION)
    except Exception:  # noqa: BLE001 - 색인이 아직 없음
        return None


def count() -> int:
    col = collection()
    return col.count() if col is not None else 0
