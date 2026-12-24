"""모범생 봇 검색: KURE-v1 벡터 + Kiwi BM25 (Postgres chatbot.chunk) → RRF 후보 20개 → bge-reranker-v2-m3-ko → 위 TOP_K개.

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


def _connect():
    import os

    import psycopg
    from dotenv import load_dotenv

    load_dotenv(config.ROOT / ".env")
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL이 없어요. .env에 넣어 주세요.")
    return psycopg.connect(url, autocommit=True)  # 읽기는 바로 끝내고, 쓰기만 transaction()으로 묶음


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


# 이 봇 · 이 장르 조각만: 봇 이름 · 조각 버전 · 임베딩 모델이 맞고, 조각 id 앞부분이 장르 (pub08-p23-c1 → 공공)
WHERE = "bot = %s and chunk_version = %s and embed_model = %s and id like %s"


def _key() -> tuple:
    return (config.BOT_NAME, config.CHUNK_VERSION, config.EMBED_MODEL, f"{config.ID_PREFIX}%")


class PgStore:
    """chatbot.chunk (Postgres + pgvector)에서 이 봇 조각을 읽고 쓴다. 거리는 코사인(<=>)."""

    def __init__(self, embeddings=None):
        self.embeddings = embeddings or make_embeddings()
        self._conn = None

    @property
    def conn(self):
        if self._conn is None or self._conn.closed:
            self._conn = _connect()
        return self._conn

    def _fetch(self, sql: str, params: tuple) -> list:
        """읽기 쿼리. 연결이 끊겼으면 (closed는 한 번 실패한 뒤에야 True) 다시 연결해 한 번만 재시도."""
        import psycopg

        def run():
            with self.conn.cursor() as cur:
                cur.execute(sql, params)
                return cur.fetchall()

        try:
            return run()
        except (psycopg.OperationalError, psycopg.InterfaceError):
            if self._conn is not None:
                self._conn.close()
            self._conn = None
            return run()  # 재시도도 실패하면 오류를 그대로 올림

    def all_docs(self) -> list:
        from langchain_core.documents import Document

        rows = self._fetch(f"select id, source, page, content, chunk_type from chatbot.chunk where {WHERE} order by id", _key())
        return [
            Document(id=i, page_content=content, metadata={
                "chunk_id": i, "source": source, "page": page, "domain": config.DOMAIN, "ocr": ctype == "그림",
            })
            for i, source, page, content, ctype in rows
        ]

    def count(self) -> int:
        return self._fetch(f"select count(*) from chatbot.chunk where {WHERE}", _key())[0][0]

    def similar_ids(self, query: str, k: int) -> list[str]:
        q = _vec(self.embeddings.embed_query(query))
        rows = self._fetch(f"select id from chatbot.chunk where {WHERE} order by embedding <=> %s::vector limit %s", (*_key(), q, k))
        return [r[0] for r in rows]

    def replace_all(self, docs: list, batch: int = 64) -> None:
        """이 봇 · 이 장르 조각을 지우고 새로 넣는다 (한 번에 커밋, 중간에 실패하면 그대로 남음).

        임베딩은 먼저 캐시(common/embed_cache.py)로 다 만들어 두고, DB에는 그다음 한 번에 넣는다 (멈춰도 이어서).
        """
        from common import embed_cache

        all_vecs = embed_cache.embed([d.page_content for d in docs], self.embeddings.embed_documents,
                                     config.EMBED_MODEL, config.VEC_CACHE)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(f"delete from chatbot.chunk where {WHERE}", _key())
            for s in range(0, len(docs), batch):
                part = docs[s:s + batch]
                vecs = all_vecs[s:s + batch]
                cur.executemany(
                    "insert into chatbot.chunk (bot, chunk_version, id, source, page, content, chunk_type, embedding, embed_model)"
                    " values (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)",
                    [(config.BOT_NAME, config.CHUNK_VERSION, d.id, d.metadata["source"], d.metadata["page"], d.page_content,
                      "그림" if d.metadata["ocr"] else "문단", _vec(v), config.EMBED_MODEL) for d, v in zip(part, vecs)],
                )


class HybridSearch:
    def __init__(self, store=None):
        from rank_bm25 import BM25Okapi

        self.store = store or PgStore()
        docs = self.store.all_docs()
        if not docs:
            raise RuntimeError(f"색인이 비어 있어요. 먼저 `python {config.BOT_NAME}/ingest.py --genre {config.GENRE}`를 돌려 주세요.")
        self.docs = {d.id: d for d in docs}
        self.ids = list(self.docs)
        self.bm25 = BM25Okapi([tokenize(self.docs[i].page_content) for i in self.ids])

    def vector_ids(self, question: str, n: int = config.CANDIDATES) -> list[str]:
        return self.store.similar_ids(question, n)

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
