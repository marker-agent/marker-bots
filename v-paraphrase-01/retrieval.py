"""조각 저장소: 이 봇 색인(snowflake-arctic-embed-l-v2.0-ko)을 Postgres chatbot.chunk에서 읽고 쓴다.

- search(query, k): 코사인 유사도 위 k개 (봇 search 도구)
- read_page(source, page): 그 쪽 조각 전부 (조각 순서대로, 봇 read_page 도구)
- similar(query, k): (id, source, page) 위 k개 (check.py --hits)
- replace_all(chunks, vecs): 이 봇 · 이 장르 조각을 지우고 다시 넣기 (ingest.py)
장르는 조각 id 앞 3글자로 거른다 (config.DOMAIN, common/genre.py). 무거운 라이브러리는 쓰는 함수 안에서 불러온다.
"""

from __future__ import annotations

import config
from common import genre as genres  # config가 레포 맨 위를 sys.path에 넣음

WHERE = "bot = %s and chunk_version = %s and embed_model = %s and id like %s"


def _key() -> tuple:
    return (config.INDEX_BOT, config.INDEX_VERSION, config.EMBED_MODEL, genres.id_like(config.DOMAIN))


def device() -> str:
    import torch

    return "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"


class Embeddings:
    """snowflake-arctic-embed-l-v2.0-ko. 질문 앞에만 "query: "를 붙이고 조각은 그대로 (모델 카드 규칙)."""

    def __init__(self):
        from sentence_transformers import SentenceTransformer

        self.model = SentenceTransformer(config.EMBED_MODEL, device=device())

    def embed_documents(self, texts: list[str]) -> list[list[float]]:
        return self.model.encode(texts, normalize_embeddings=True, batch_size=8).tolist()

    def embed_query(self, text: str) -> list[float]:
        return self.model.encode(config.QUERY_PREFIX + text, normalize_embeddings=True).tolist()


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


def _row(r) -> dict:
    i, s, p, ct, t, sim = r
    return {"chunk_id": i, "source": s, "page": p, "chunk_type": ct, "text": t, "similarity": float(sim)}


class Store:
    def __init__(self, embeddings=None):
        self.emb = embeddings or Embeddings()
        self.conn = _connect()

    def count(self) -> int:
        return self.conn.execute(f"select count(*) from chatbot.chunk where {WHERE}", _key()).fetchone()[0]

    def search(self, query: str, k: int) -> list[dict]:
        q = _vec(self.emb.embed_query(query))
        rows = self.conn.execute(
            f"select id, source, page, chunk_type, content, 1 - (embedding <=> %s::vector) from chatbot.chunk where {WHERE}"
            " order by embedding <=> %s::vector limit %s", (q, *_key(), q, k)).fetchall()
        return [_row(r) for r in rows]

    def similar(self, query: str, k: int) -> list[tuple[str, str, int]]:
        """(id, source, page) 위 k개 (검색 hit@k 확인용)."""
        q = _vec(self.emb.embed_query(query))
        return self.conn.execute(
            f"select id, source, page from chatbot.chunk where {WHERE} order by embedding <=> %s::vector limit %s",
            (*_key(), q, k)).fetchall()

    def read_page(self, source: str, page: int) -> list[dict]:
        """그 쪽 조각 전부. 조각 id 끝 순서(c1, c2 … / o1 …)대로."""
        rows = self.conn.execute(
            f"select id, source, page, chunk_type, content, 1.0 from chatbot.chunk where {WHERE} and source = %s and page = %s",
            (*_key(), source, page)).fetchall()
        hits = [_row(r) for r in rows]
        return sorted(hits, key=lambda h: int(h["chunk_id"].rsplit("-", 1)[1][1:]))

    def replace_all(self, chunks: list[dict], vecs: list[list[float]], batch: int = 200) -> None:
        """이 봇 · 이 장르 조각을 지우고 새로 넣는다 (한 번에 커밋, 중간에 실패하면 그대로 남음). 벡터는 미리 계산해서 받는다."""
        assert len(chunks) == len(vecs)
        with self.conn.transaction(), self.conn.cursor() as cur:
            cur.execute(f"delete from chatbot.chunk where {WHERE}", _key())
            rows = [(config.INDEX_BOT, config.CHUNK_VERSION, c["chunk_id"], c["source"], c["page"], c["content"],
                     c.get("chunk_type", "문단"), _vec(v), config.EMBED_MODEL) for c, v in zip(chunks, vecs)]
            for s in range(0, len(rows), batch):
                cur.executemany(
                    "insert into chatbot.chunk (bot, chunk_version, id, source, page, content, chunk_type, embedding, embed_model)"
                    " values (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s)", rows[s:s + batch])
