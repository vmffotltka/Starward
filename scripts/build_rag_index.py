"""F3022 RAG 색인 만들기: 한국어 위키백과 관측 관련 문서 수집 → 분할 → 임베딩 → Chroma 저장.

실행: python scripts/build_rag_index.py [--rebuild]
결과: data/chroma (색인), data/rag/corpus.jsonl (원문), docs/rag_sources.md (출처 목록)
"""
from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import requests

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "backend"))
sys.stdout.reconfigure(errors="replace")

from langchain_text_splitters import RecursiveCharacterTextSplitter  # noqa: E402

from app.rag import store  # noqa: E402

TITLES = [
    # 유성우·유성
    "유성", "유성우", "쌍둥이자리 유성우", "페르세우스자리 유성우", "사분의자리 유성우", "사자자리 유성우",
    "오리온자리 유성군", "물병자리 에타 유성우", "파에톤 (소행성)", "혜성",
    # 하늘의 밝기·관측 조건
    "광공해", "박명", "보틀 등급", "시상 (천문학)", "대기 소광", "황도광", "야간 시력",
    # 달·해
    "달", "달의 위상", "월령", "삭망월", "보름달", "초승달", "월식", "일식",
    # 천체
    "은하수", "우리은하", "안드로메다은하", "플레이아데스성단", "오리온 대성운", "북극성", "북두칠성",
    "목성", "토성", "금성", "화성", "별자리", "오리온자리", "카시오페이아자리", "여름의 대삼각형", "겨울의 대삼각형",
    "합 (천문학)", "충 (천문학)",
    # 장비·사진
    "쌍안경", "천체 망원경", "천체사진", "적도의",
    # 국내 관측 시설
    "보현산천문대", "소백산천문대", "한국천문연구원",
]
API = "https://ko.wikipedia.org/w/api.php"
HEADERS = {"User-Agent": "AstroObservationPlanner/1.0 (educational project; python-requests)"}


def fetch(title: str) -> dict | None:
    for attempt in range(6):
        r = requests.get(API, params={"action": "query", "prop": "extracts|info", "explaintext": 1, "redirects": 1,
                                      "inprop": "url", "titles": title, "format": "json"}, headers=HEADERS, timeout=15)
        if r.status_code in (429, 503):           # 호출 제한: Retry-After 또는 지수 대기 후 재시도
            wait = float(r.headers.get("Retry-After") or 2 ** attempt * 2)
            print(f"    ({r.status_code}) {wait:.0f}초 대기 후 재시도")
            time.sleep(min(wait, 60))
            continue
        r.raise_for_status()
        break
    else:
        raise requests.HTTPError(f"{title}: 재시도 초과")
    pages = r.json()["query"]["pages"]
    page = next(iter(pages.values()))
    if "missing" in page or not page.get("extract"):
        return None
    text = page["extract"]
    for cut in ("\n== 같이 보기 ==", "\n== 각주 ==", "\n== 참고 문헌 ==", "\n== 외부 링크 =="):
        text = text.split(cut)[0]
    return {"title": page["title"], "url": page["fullurl"], "text": text.strip()}


def main() -> int:
    rebuild = "--rebuild" in sys.argv
    corpus_path = ROOT / "data" / "rag" / "corpus.jsonl"
    corpus_path.parent.mkdir(parents=True, exist_ok=True)

    docs, missing = [], []
    for t in TITLES:
        try:
            d = fetch(t)
        except requests.RequestException as e:
            print(f"  ! {t}: {type(e).__name__} {str(e)[:80]}")
            missing.append(t)
            continue
        if d and len(d["text"]) > 200:
            if d["title"] not in {x["title"] for x in docs}:
                docs.append(d)
                print(f"  + {d['title']:<20} {len(d['text']):>6}자")
        else:
            missing.append(t)
            print(f"  - {t} (문서 없음)")
        time.sleep(1.0)
    corpus_path.write_text("\n".join(json.dumps(d, ensure_ascii=False) for d in docs), encoding="utf-8")

    splitter = RecursiveCharacterTextSplitter(chunk_size=700, chunk_overlap=100, separators=["\n\n", "\n", ". ", " "])
    ids, texts, metas = [], [], []
    for d in docs:
        for i, chunk in enumerate(splitter.split_text(d["text"])):
            ids.append(f"{d['title']}#{i}")
            texts.append(f"[{d['title']}] {chunk}")
            metas.append({"title": d["title"], "url": d["url"], "chunk": i,
                          "source": store.SOURCE, "license": store.LICENSE})

    if rebuild:
        c = store.client(create=True)
        try:
            c.delete_collection(store.COLLECTION)
        except Exception:  # noqa: BLE001
            pass
    col = store.collection(create=True)
    emb = store.embedder()
    B = 64
    for s in range(0, len(texts), B):
        vecs = emb.embed_documents(texts[s:s + B])
        col.upsert(ids=ids[s:s + B], documents=texts[s:s + B], metadatas=metas[s:s + B], embeddings=vecs)
        print(f"  임베딩 {min(s + B, len(texts))}/{len(texts)}")

    lines = ["# RAG 색인 출처 (F3022)", "",
             f"- 출처: {store.SOURCE} — 라이선스 {store.LICENSE} (본문을 인용할 때 문서 제목과 링크를 함께 표시)",
             f"- 임베딩: text-embedding-3-small (SSAFY GMS), 분할: 700자 / 겹침 100자, 저장: Chroma (`data/chroma`)",
             f"- 문서 {len(docs)}개, 청크 {len(texts)}개", "", "| 문서 | 길이(자) | 링크 |", "|---|---|---|"]
    lines += [f"| {d['title']} | {len(d['text'])} | {d['url']} |" for d in docs]
    if missing:
        lines += ["", "수집하지 못한 제목(문서 없음): " + ", ".join(missing)]
    (ROOT / "docs" / "rag_sources.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"\n문서 {len(docs)}개 / 청크 {len(texts)}개 색인 완료 (컬렉션 {col.count()}건)")
    return 0


if __name__ == "__main__":
    sys.exit(main())
