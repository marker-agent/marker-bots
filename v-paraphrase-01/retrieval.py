"""조각 읽기: v-table-01 버전 6 조각(KURE-v1, 금융)을 Postgres chatbot.chunk에서 읽는다 (읽기만, 안 씀).

- search(query, k): 코사인 유사도 위 k개
- read_page(source, page): 그 쪽 조각 전부 (조각 순서대로)
무거운 라이브러리는 쓰는 함수 안에서 불러온다.
"""

from __future__ import annotations

import config

WHERE = "bot = %s and chunk_version = %s and embed_model = %s and id like %s"


def _key() -> tuple:
    return (config.INDEX_BOT, config.INDEX_VERSION, config.EMBED_MODEL, f"{config.INDEX_PREFIX}%")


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
    def __init__(self):
        from langchain_huggingface import HuggingFaceEmbeddings

        import torch

        dev = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
        self.emb = HuggingFaceEmbeddings(model_name=config.EMBED_MODEL, model_kwargs={"device": dev},
                                         encode_kwargs={"normalize_embeddings": True})
        self.conn = _connect()

    def count(self) -> int:
        return self.conn.execute(f"select count(*) from chatbot.chunk where {WHERE}", _key()).fetchone()[0]

    def search(self, query: str, k: int) -> list[dict]:
        q = _vec(self.emb.embed_query(query))
        rows = self.conn.execute(
            f"select id, source, page, chunk_type, content, 1 - (embedding <=> %s::vector) from chatbot.chunk where {WHERE}"
            " order by embedding <=> %s::vector limit %s", (q, *_key(), q, k)).fetchall()
        return [_row(r) for r in rows]

    def read_page(self, source: str, page: int) -> list[dict]:
        """그 쪽 조각 전부. 조각 id 끝 순서(c1, c2 … / o1 …)대로."""
        rows = self.conn.execute(
            f"select id, source, page, chunk_type, content, 1.0 from chatbot.chunk where {WHERE} and source = %s and page = %s",
            (*_key(), source, page)).fetchall()
        hits = [_row(r) for r in rows]
        return sorted(hits, key=lambda h: int(h["chunk_id"].rsplit("-", 1)[1][1:]))
