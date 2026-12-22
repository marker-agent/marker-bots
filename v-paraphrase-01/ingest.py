"""의역 봇 색인: 장르 PDF → pypdf 글자 → 머리말 · 꼬리말 지우기 → 1,000자 · 겹침 없이 문장 끝에서 → snowflake-arctic-embed-l-v2.0-ko → Postgres chatbot.chunk.

- 기존 봇과 다르게: 임베딩 arctic-embed-ko (다른 봇 KURE-v1 · e5-large, MARKER BGE-m3-ko), 1,000자 · 겹침 0, 조각 앞 제목 없음.
- 조각은 쪽을 넘지 않는다. 끊긴 앞뒤는 봇이 read_page로 쪽 전체를 읽어 잇는다.
- OCR · 표 처리는 안 한다. 모두 chunk_type '문단'.
- documents.csv의 rag_exclude_pages(교육 공식 Q&A)는 색인하지 않는다. 법률 문서는 장르 폴더에 없다.
- 똑같은 조각은 같은 쪽 안에서만 하나로 줄인다 (채점은 (source, page)로 맞춰서).

실행 (레포 맨 위에서):
    python v-paraphrase-01/ingest.py --genre all          # 4장르를 처음부터 다시 (이 봇 · 이 장르 · 이 chunk_version 조각만). 임베딩은 캐시해서 멈춰도 이어서 함
    python v-paraphrase-01/ingest.py --genre finance --dry-run   # DB에 안 넣고 조각만 data/chunks/v-paraphrase-01-finance.jsonl로
문서는 먼저 받아 두기 (장르마다):
    hf download marker-agent/marker-rag-dec2026-finance --repo-type dataset --local-dir data/hf/marker-rag-dec2026-finance
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from common import embed_cache  # noqa: E402  (config가 레포 맨 위를 sys.path에 넣음)
from common import genre as genres  # noqa: E402
from textprep import chunk_id, clean_page, exclude_pages, norm, repeated_lines, split_page, strip_lines  # noqa: E402


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text}. 머리말 · 꼬리말은 지운 뒤. 글자가 없는 쪽도 OCR하지 않는다."""
    from pypdf import PdfReader

    raw = [clean_page(p.extract_text()) for p in PdfReader(str(pdf)).pages]
    drop = repeated_lines(raw, min_pages=config.MIN_PAGES_FOR_REPEAT)
    return [{"page": i, "text": strip_lines(t, drop)} for i, t in enumerate(raw, start=1) if i not in skip]


def documents() -> list[dict]:
    if not config.DOCS_CSV.exists():
        raise SystemExit(f"문서가 없어요: {config.DOC_DIR} (위 docstring의 hf download를 먼저)")
    with config.DOCS_CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_chunks() -> list[dict]:
    chunks: list[dict] = []
    for row in documents():
        skip = exclude_pages(row.get("rag_exclude_pages", ""))
        empty = 0
        for p in read_pdf(config.PDF_DIR / row["file_name"], skip):
            seen: set[str] = set()  # 쪽 안에서만 중복 줄이기
            pieces = split_page(p["text"], config.CHUNK_SIZE)
            empty += not pieces
            seq = 0
            for piece in pieces:
                if norm(piece) in seen:
                    continue
                seen.add(norm(piece))
                seq += 1
                chunks.append({"chunk_id": chunk_id(row["doc_id"], p["page"], seq), "source": row["file_name"],
                               "page": p["page"], "domain": config.DOMAIN, "chunk_type": "문단", "content": piece})
        note = f" (글자 없는 쪽 {empty}, 뺀 쪽 {len(skip)})" if empty or skip else ""
        print(f"  {row['file_name']}: 누적 {len(chunks)}조각{note}", flush=True)
    return chunks


def ingest(dry_run: bool) -> None:
    chunks = build_chunks()
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_id가 겹쳐요"
    assert all(genres.genre_of(i) == config.GENRE for i in ids), "조각 id 앞부분이 장르와 달라요"
    if dry_run:
        config.CHUNKS_OUT.parent.mkdir(parents=True, exist_ok=True)
        with config.CHUNKS_OUT.open("w", encoding="utf-8") as f:
            for c in chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        print(f"완료 (dry-run): {len(chunks)}조각 · {sum(len(c['content']) for c in chunks):,}자 → {config.CHUNKS_OUT}")
        return

    from retrieval import Embeddings, Store

    emb = None

    def embed_documents(texts: list[str]) -> list[list[float]]:
        nonlocal emb
        emb = emb or Embeddings()  # 캐시에 다 있으면 모델을 안 올린다
        return emb.embed_documents(texts)

    vecs = embed_cache.embed([c["content"] for c in chunks], embed_documents, config.EMBED_MODEL, config.VEC_CACHE, batch=64)
    store = Store(embeddings=object())  # 벡터는 이미 계산함 (DB 넣기만)
    store.replace_all(chunks, vecs)  # 이 봇 · 이 장르 조각만 지우고 다시
    print(f"완료: {len(chunks)}조각 → chatbot.chunk (bot={config.INDEX_BOT}, genre={config.GENRE}, "
          f"chunk_version={config.CHUNK_VERSION}, DB {store.count()}행)", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="DB에 안 넣고 조각만 jsonl로")
    genres.add_arg(ap, allow_all=True)
    args = ap.parse_args()
    for genre in genres.chosen(args.genre, config.GENRE):
        config.set_genre(genre)
        print(f"== {genre} ==", flush=True)
        ingest(args.dry_run)


if __name__ == "__main__":
    main()
