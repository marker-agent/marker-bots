"""실손 조각(chunk_silson.py 출력) → KURE-v1 임베딩 → Postgres chatbot.chunk (meta jsonb 포함).

- 임베딩은 common/embed_cache로 캐시한다 (data/chunks/ins-silson.vec.jsonl, 멈춰도 이어서). CPU로 4,500조각에 2시간쯤.
- DB에는 --insert를 줄 때만 넣는다. 이 봇 · 이 chunk_version · KURE-v1 · id가 ins로 시작하는 행만 지우고 새로 넣는다 (한 번에 커밋).
- 지우고 넣기라서, 조각 파일에 문서 10개(DOCS)가 다 있어야 넣는다. 문서 하나만 다시 자른 파일이면 멈춘다 (나머지 9개가 지워지지 않게).
- 봇 이름(--bot)은 보험 봇 담당이 정한다. 다른 봇 · 다른 장르 행은 건드리지 않는다.

사용 (marker-bots 맨 위에서):
    python insurance/index_silson.py                                  # 임베딩만 (캐시)
    python insurance/index_silson.py --insert --bot <봇 이름>         # 임베딩 + DB 넣기
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "insurance"))
from common import embed_cache  # noqa: E402
from chunk_silson import DOCS, ID_PREFIX  # noqa: E402

EMBED_MODEL = "nlpai-lab/KURE-v1"  # 다른 봇과 같은 이름으로 embed_model 칸에 넣음
CHUNKS = ROOT / "data" / "chunks" / "ins-silson.jsonl"
VEC_CACHE = ROOT / "data" / "chunks" / "ins-silson.vec.jsonl"
WHERE = "bot = %s and chunk_version = %s and embed_model = %s and id like %s"


def load(path: Path) -> list[dict]:
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]
    ids = [r["id"] for r in rows]
    assert len(ids) == len(set(ids)), "조각 id 겹침"
    assert all(i.startswith(ID_PREFIX) for i in ids), f"{ID_PREFIX}로 시작하지 않는 조각 id"
    return rows


def check_docs(rows: list[dict]) -> None:
    """DOCS의 문서가 하나도 빠지지 않았는지 (--insert 전에). 빠지면 ValueError."""
    want = {f"{ID_PREFIX}{d[0][5:]}" for d in DOCS}  # INS-D01 → ins01
    have = {r["id"].split("-p")[0] for r in rows}
    missing, extra = sorted(want - have), sorted(have - want)
    if missing or extra:
        raise ValueError(f"조각 파일의 문서가 DOCS와 달라요. 빠진 문서 {missing}, 모르는 문서 {extra}. "
                         "python insurance/chunk_silson.py 로 문서 10개를 다 다시 자른 뒤 넣어 주세요.")


def embed(rows: list[dict]) -> list[list[float]]:
    from sentence_transformers import SentenceTransformer

    model = None

    def embed_documents(texts: list[str]) -> list[list[float]]:
        nonlocal model
        if model is None:  # 캐시에 다 있으면 모델을 안 불러옴
            model = SentenceTransformer(EMBED_MODEL)
        return model.encode(texts, normalize_embeddings=True, batch_size=16).tolist()

    return embed_cache.embed([r["content"] for r in rows], embed_documents, EMBED_MODEL, VEC_CACHE)


def _vec(v) -> str:
    return "[" + ",".join(f"{x:.7g}" for x in v) + "]"


def insert(rows: list[dict], vecs: list[list[float]], bot: str, version: int, batch: int = 200) -> int:
    import psycopg
    from dotenv import load_dotenv

    load_dotenv(ROOT / ".env")
    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL이 없어요. .env에 넣어 주세요.")
    check_docs(rows)
    key = (bot, version, EMBED_MODEL, ID_PREFIX + "%")
    data = [(bot, version, r["id"], r["source"], r["page"], r["content"], r["chunk_type"], _vec(v), EMBED_MODEL,
             json.dumps(r["meta"], ensure_ascii=False)) for r, v in zip(rows, vecs)]
    with psycopg.connect(url, autocommit=True) as conn, conn.transaction(), conn.cursor() as cur:
        cur.execute(f"delete from chatbot.chunk where {WHERE}", key)
        for s in range(0, len(data), batch):
            cur.executemany(
                "insert into chatbot.chunk (bot, chunk_version, id, source, page, content, chunk_type, embedding, embed_model, meta)"
                " values (%s, %s, %s, %s, %s, %s, %s, %s::vector, %s, %s::jsonb)", data[s:s + batch])
        cur.execute(f"select count(*) from chatbot.chunk where {WHERE}", key)
        return cur.fetchone()[0]


def main() -> None:
    ap = argparse.ArgumentParser(description="실손 조각 임베딩 (+ DB 넣기)")
    ap.add_argument("--chunks", type=Path, default=CHUNKS)
    ap.add_argument("--insert", action="store_true", help="DB chatbot.chunk에 넣기 (없으면 임베딩만)")
    ap.add_argument("--bot", help="chatbot.chunk의 bot 칸 (--insert면 꼭 필요)")
    ap.add_argument("--chunk-version", type=int, default=1)
    args = ap.parse_args()
    if args.insert and not args.bot:
        ap.error("--insert에는 --bot이 필요해요")
    rows = load(args.chunks)
    if args.insert:
        check_docs(rows)  # 임베딩(오래 걸림) 전에 먼저 확인
    vecs = embed(rows)
    print(f"임베딩 완료: {len(vecs)}개 · {len(vecs[0])}차원")
    if args.insert:
        n = insert(rows, vecs, args.bot, args.chunk_version)
        print(f"DB: bot={args.bot} chunk_version={args.chunk_version} {EMBED_MODEL} ins% → {n}행")


if __name__ == "__main__":
    main()
