"""자신감 과잉 봇 조각 저장소: multilingual-e5-large 벡터 → Postgres chatbot.chunk (pgvector, 코사인).

색인(ingest.py)과 확인(check.py)에 쓴다. 봇도 가져다 쓸 수 있다 (답하는 검색 방식은 봇 담당이 정한다).
무거운 라이브러리는 쓰는 함수 안에서 불러온다.
"""

from __future__ import annotations

import config


def device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


class E5Embeddings:
    """multilingual-e5-large. e5는 글 앞에 "passage: " (조각) / "query: " (질문)를 붙여야 제대로 동작한다."""

    def __init__(self):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(config.EMBED_MODEL, device=device())

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        vecs = self.model.encode([config.PASSAGE_PREFIX + t for t in texts], normalize_embeddings=True, batch_size=16)
        return vecs.tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode(config.QUERY_PREFIX + text, normalize_embeddings=True).tolist()


def make_embeddings() -> E5Embeddings:
    """multilingual-e5-large (1024차원, 길이 맞춤 켬, 512토큰까지)."""
    return E5Embeddings()


def _connect():
    import os

    import psycopg
    from dotenv import load_dotenv

    load_dotenv(config.ROOT / ".env")
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL이 없어요. .env에 넣어 주세요.")
    return psycopg.connect(url, autocommit=True)


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


# 이 봇 · 이 장르 조각만: 봇 이름 · 조각 버전 · 임베딩 모델이 맞고, 조각 id 앞부분이 장르 (fin03-p12-c1 → 금융)
WHERE = "bot = %s and chunk_version = %s and embed_model = %s and id like %s"


def _key() -> tuple:
    return (config.BOT_NAME, config.CHUNK_VERSION, config.EMBED_MODEL, f"{config.ID_PREFIX}%")


class PgStore:
    """chatbot.chunk에서 이 봇 조각을 읽고 쓴다."""

    def __init__(self, embeddings=None):
        self.embeddings = embeddings or make_embeddings()
        self.conn = _connect()

    def count(self) -> int:
        with self.conn.cursor() as cur:
            cur.execute(f"select count(*) from chatbot.chunk where {WHERE}", _key())
            return cur.fetchone()[0]

    def similar(self, query: str, k: int) -> list[tuple[str, str, int, str]]:
        """(id, source, page, chunk_type) 위 k개."""
        q = _vec(self.embeddings.embed_query(query))
        with self.conn.cursor() as cur:
            cur.execute(f"select id, source, page, chunk_type from chatbot.chunk where {WHERE} order by embedding <=> %s::vector limit %s",
                        (*_key(), q, k))
            return cur.fetchall()

    def search(self, query: str, k: int) -> list[dict]:
        """봇 답에 쓸 조각 위 k개: {chunk_id, source, page, chunk_type, text, similarity}.

        similarity는 코사인 유사도 (1 - 코사인 거리, 클수록 질문과 가까움). v-verbose-01 search와 같은 기준."""
        q = _vec(self.embeddings.embed_query(query))
        with self.conn.cursor() as cur:
            cur.execute(f"select id, source, page, chunk_type, content, 1 - (embedding <=> %s::vector) as sim from chatbot.chunk where {WHERE}"
                        " order by embedding <=> %s::vector limit %s", (q, *_key(), q, k))
            rows = cur.fetchall()
        return [{"chunk_id": i, "source": s, "page": p, "chunk_type": ct, "text": t, "similarity": float(sim)}
                for i, s, p, ct, t, sim in rows]

    def replace_all(self, docs: list[dict], vecs: list[list[float]], batch: int = 200) -> None:
        """이 봇 · 이 장르 조각을 지우고 새로 넣는다 (한 번에 커밋, 중간에 실패하면 그대로 남음). 벡터는 미리 계산해서 받는다."""
        assert len(docs) == len(vecs)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(f"delete from chatbot.chunk where {WHERE}", _key())
            rows = [(config.BOT_NAME, config.CHUNK_VERSION, d["chunk_id"], d["source"], d["page"], d["content"],
                     d.get("chunk_type", "문단"), _vec(v), config.EMBED_MODEL) for d, v in zip(docs, vecs)]
            for s in range(0, len(rows), batch):
                cur.executemany(
                    "insert into chatbot.chunk (bot, chunk_version, id, source, page, content, chunk_type, embedding, embed_model)"
                    " values (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)", rows[s:s + batch])
