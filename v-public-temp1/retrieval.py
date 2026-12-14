"""공공 봇 검색: KURE-v1 벡터 + Kiwi BM25 → RRF 후보 20개 → bge-reranker-v2-m3-ko → 위 TOP_K개.

리랭커는 내 컴퓨터에서 돌아서 LLM 호출이 늘지 않는다.
무거운 라이브러리는 쓰는 함수 안에서 불러온다.
"""

from __future__ import annotations

from functools import lru_cache

import config
from textprep import rrf_fuse

# 남길 품사: 명사 · 수사 · 동사 · 형용사 · 숫자 · 영문 (조사 · 어미 · 기호는 버림)
KEEP_TAGS = frozenset({"NNG", "NNP", "NR", "VV", "VA", "SN", "SL"})


@lru_cache(maxsize=1)
def _kiwi():
    from kiwipiepy import Kiwi

    return Kiwi()


def tokenize(text: str) -> list[str]:
    return [t.form.lower() if t.tag == "SL" else t.form for t in _kiwi().tokenize(text) if t.tag in KEEP_TAGS]


def device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


def make_embeddings():
    """KURE-v1 (1024차원, 길이 맞춤 켬 → 코사인 유사도가 0~1로 깔끔)."""
    from langchain_huggingface import HuggingFaceEmbeddings

    return HuggingFaceEmbeddings(
        model_name=config.EMBED_MODEL,
        model_kwargs={"device": device()},
        encode_kwargs={"normalize_embeddings": True},
    )


def load_store(embeddings=None):
    from langchain_chroma import Chroma

    return Chroma(
        collection_name=config.COLLECTION,
        embedding_function=embeddings or make_embeddings(),
        persist_directory=str(config.CHROMA_DIR),
        collection_metadata={"hnsw:space": "cosine"},  # 기본값 L2가 아니라 코사인
    )


class HybridSearch:
    def __init__(self, store=None):
        from langchain_core.documents import Document
        from rank_bm25 import BM25Okapi

        self.store = store or load_store()
        got = self.store.get(include=["documents", "metadatas"])
        if not got["ids"]:
            raise RuntimeError(f"색인이 비어 있어요. 먼저 `python {config.BOT_NAME}/ingest.py`를 돌려 주세요.")
        self.docs = {
            i: Document(id=i, page_content=text, metadata=meta)
            for i, text, meta in zip(got["ids"], got["documents"], got["metadatas"])
        }
        self.ids = list(self.docs)
        self.bm25 = BM25Okapi([tokenize(self.docs[i].page_content) for i in self.ids])

    def vector_ids(self, question: str, n: int = config.CANDIDATES) -> list[str]:
        return [d.id for d in self.store.similarity_search(question, k=n)]

    def bm25_ids(self, question: str, n: int = config.CANDIDATES) -> list[str]:
        scores = self.bm25.get_scores(tokenize(question))
        top = sorted(range(len(self.ids)), key=lambda j: -scores[j])[:n]
        return [self.ids[j] for j in top if scores[j] > 0]

    def candidates(self, query: str) -> list:
        fused = rrf_fuse([self.vector_ids(query), self.bm25_ids(query)], k=config.RRF_K)
        return [self.docs[i] for i in fused[: config.CANDIDATES]]

    def search(self, query: str, k: int = config.TOP_K) -> list[tuple]:
        """(조각, 리랭커 점수) 위 k개. 점수가 높을수록 질문과 맞음."""
        docs = self.candidates(query)
        if not docs:
            return []
        scores = _reranker().predict([(query, d.page_content) for d in docs])
        ranked = sorted(zip(docs, (float(s) for s in scores)), key=lambda x: -x[1])
        return ranked[:k]


@lru_cache(maxsize=1)
def _reranker():
    from sentence_transformers import CrossEncoder

    return CrossEncoder(config.RERANK_MODEL, device=device(), max_length=config.RERANK_MAX_LEN)
