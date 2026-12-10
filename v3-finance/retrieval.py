"""v3 검색: KURE-v1 벡터 검색 + Kiwi 형태소 분석 BM25 키워드 검색 → RRF로 합치기.

v2와 같은 것: 조각(1000자 · 겹침 0), Kiwi BM25, 후보 각 20개 · RRF(같은 무게), LLM에 넘기는 조각 1개.
v3에서 바꾼 것: 벡터 검색의 임베딩 하나 (ko-sroberta → KURE-v1, kure_store.py의 v3 전용 Chroma).

무거운 라이브러리(kiwipiepy · rank_bm25 · Chroma)는 쓰는 함수 안에서 불러온다.
그래서 tests/는 키 · Chroma 없이도 rrf_fuse() 같은 순수 함수를 검사할 수 있다.
"""

from __future__ import annotations

import sys
from functools import lru_cache
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))  # 공통 폴더 불러오기
sys.path.insert(0, str(Path(__file__).resolve().parent))  # kure_store

# ── v3 검색 설정 (v2와 같음) ──────────────────────────────────────
CANDIDATES = 20  # 벡터 · BM25 각각 위에서 몇 개를 RRF에 넣을지
RRF_K = 60  # RRF 상수 (원 논문 값). 1 / (RRF_K + 순위)를 더한다
# 남길 품사 (Kiwi 세종 품사표). 조사(J*) · 어미(E*) · 접사 · 기호는 버린다.
#   NNG 일반명사 · NNP 고유명사 · NR 수사 / VV 동사 · VA 형용사 / SN 숫자 · SL 영문
KEEP_TAGS = frozenset({"NNG", "NNP", "NR", "VV", "VA", "SN", "SL"})


@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi

    return Kiwi()


def tokenize(text: str) -> list[str]:
    """Kiwi로 형태소를 나누고 명사 · 동사 · 숫자 · 영문만 남긴다. 영문은 소문자로."""
    return [t.form.lower() if t.tag == "SL" else t.form for t in _kiwi().tokenize(text) if t.tag in KEEP_TAGS]


def rrf_fuse(rankings: list[list[str]], k: int = RRF_K) -> list[str]:
    """여러 검색의 순위(조각 id 목록)를 RRF로 합친다. 점수가 같으면 먼저 나온 순서."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda d: -scores[d])  # sorted는 안정 정렬이라 동점은 처음 본 순서


class HybridSearch:
    """벡터(Chroma) + BM25(Kiwi) 하이브리드 검색. 조각 목록은 같은 Chroma에서 꺼낸다."""

    def __init__(self, store=None):
        from langchain_core.documents import Document
        from rank_bm25 import BM25Okapi
        from kure_store import load_store  # v3: KURE-v1 Chroma (v2는 common의 ko-sroberta Chroma)

        self.store = store or load_store()
        got = self.store.get(include=["documents", "metadatas"])
        self.docs = {
            i: Document(id=i, page_content=text, metadata=meta)
            for i, text, meta in zip(got["ids"], got["documents"], got["metadatas"])
        }
        self.ids = list(self.docs)
        self.bm25 = BM25Okapi([tokenize(self.docs[i].page_content) for i in self.ids])

    def vector_ids(self, question: str, n: int = CANDIDATES) -> list[str]:
        return [d.id for d in self.store.similarity_search(question, k=n)]

    def bm25_ids(self, question: str, n: int = CANDIDATES) -> list[str]:
        scores = self.bm25.get_scores(tokenize(question))
        top = sorted(range(len(self.ids)), key=lambda j: -scores[j])[:n]
        return [self.ids[j] for j in top if scores[j] > 0]  # 겹치는 낱말이 없으면 순위에 넣지 않는다

    def search(self, question: str, k: int = 1) -> list:
        """벡터 · BM25 순위를 RRF로 합쳐 위에서 k개 조각(Document)을 돌려준다."""
        fused = rrf_fuse([self.vector_ids(question), self.bm25_ids(question)])
        return [self.docs[i] for i in fused[:k]]
