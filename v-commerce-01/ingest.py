"""커머스 봇 색인: 커머스 PDF → pypdf 글자만 → 머리말 · 꼬리말 지우기 → 800/100 → KURE-v1 → Postgres chatbot.chunk.

- 12/15 회의 C 봇 설계대로 **OCR · 표 처리를 하지 않는다.** 표는 pypdf가 읽은 그대로 (행이 풀림).
- 문서 제목은 붙이지 않는다 (나머지는 평범하게: 다른 봇과 같은 KURE-v1 · 800/100).
- documents.csv의 rag_exclude_pages는 색인하지 않는다 (커머스는 지금 없음).
- 똑같은 조각은 같은 문서 안에서만 하나로 줄인다.

실행 (레포 맨 위에서):
    python v-commerce-01/ingest.py            # 처음부터 다시 만든다 (이 봇 조각만). 임베딩은 캐시해서 멈춰도 이어서 함
    python v-commerce-01/ingest.py --dry-run  # DB에 안 넣고 조각만 data/chunks/v-commerce-01.jsonl로
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-commerce --repo-type dataset --local-dir data/hf/marker-rag-dec2026-commerce
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from textprep import chunk_id, exclude_pages, norm, repeated_lines, strip_lines  # noqa: E402


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text}. 머리말 · 꼬리말은 지운 뒤. 글자가 없는 쪽도 OCR하지 않는다."""
    from pypdf import PdfReader

    raw = [p.extract_text() or "" for p in PdfReader(str(pdf)).pages]
    drop = repeated_lines(raw, min_pages=config.MIN_PAGES_FOR_REPEAT)
    return [{"page": i, "text": strip_lines(t, drop)} for i, t in enumerate(raw, start=1) if i not in skip]


def documents() -> list[dict]:
    if not config.DOCS_CSV.exists():
        raise SystemExit(f"문서가 없어요: {config.DOC_DIR} (위 docstring의 hf download를 먼저)")
    with config.DOCS_CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_chunks() -> list[dict]:
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP, separators=["\n\n", "\n", " ", ""]
    )
    chunks: list[dict] = []
    for row in documents():
        pdf = config.PDF_DIR / row["file_name"]
        skip = exclude_pages(row.get("rag_exclude_pages", ""))
        seen: set[str] = set()
        empty = 0
        for p in read_pdf(pdf, skip):
            pieces = [s for s in splitter.split_text(p["text"]) if norm(s)]
            empty += not pieces
            for seq, piece in enumerate(pieces, start=1):
                if norm(piece) in seen:
                    continue
                seen.add(norm(piece))
                chunks.append({"chunk_id": chunk_id(row["doc_id"], p["page"], seq), "source": row["file_name"],
                               "page": p["page"], "domain": config.DOMAIN, "content": piece})
        note = f" (글자 없는 쪽 {empty})" if empty else ""
        print(f"  {row['file_name']}: 누적 {len(chunks)}조각{note}", flush=True)
    return chunks


def embed_cached(chunks: list[dict], batch: int = 32) -> list[list[float]]:
    """조각마다 벡터. data/chunks/에 배치마다 저장해서, 중간에 멈춰도 다시 돌리면 이어서 한다.

    캐시 키는 (임베딩 모델, 조각 글 sha1)이라 글이 바뀐 조각만 다시 계산한다.
    """
    import hashlib
    import time

    from retrieval import make_embeddings

    def key(c: dict) -> str:
        return hashlib.sha1(f"{config.EMBED_MODEL}\n{c['content']}".encode()).hexdigest()

    cache: dict[str, list[float]] = {}
    if config.VEC_CACHE.exists():
        with config.VEC_CACHE.open(encoding="utf-8") as f:
            for line in f:
                row = json.loads(line)
                cache[row["key"]] = row["vec"]
    todo = [c for c in chunks if key(c) not in cache]
    print(f"임베딩: 캐시 {len(chunks) - len(todo)}개 · 새로 {len(todo)}개 ({config.EMBED_MODEL})", flush=True)
    if todo:
        emb = make_embeddings()
        config.VEC_CACHE.parent.mkdir(parents=True, exist_ok=True)
        start = time.time()
        with config.VEC_CACHE.open("a", encoding="utf-8") as f:
            for s in range(0, len(todo), batch):
                part = todo[s:s + batch]
                for c, v in zip(part, emb.embed_documents([c["content"] for c in part])):
                    cache[key(c)] = v
                    f.write(json.dumps({"key": key(c), "vec": v}) + "\n")
                f.flush()
                done = min(s + batch, len(todo))
                left = (time.time() - start) / done * (len(todo) - done) / 60
                print(f"  임베딩 {done}/{len(todo)} (남은 시간 약 {left:.0f}분)", flush=True)
    return [cache[key(c)] for c in chunks]


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--dry-run", action="store_true", help="DB에 안 넣고 조각만 jsonl로")
    args = ap.parse_args()

    chunks = build_chunks()
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_id가 겹쳐요"
    if args.dry_run:
        config.CHUNKS_OUT.parent.mkdir(parents=True, exist_ok=True)
        with config.CHUNKS_OUT.open("w", encoding="utf-8") as f:
            for c in chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        print(f"완료 (dry-run): {len(chunks)}조각 → {config.CHUNKS_OUT}")
        return

    from retrieval import PgStore

    vecs = embed_cached(chunks)
    store = PgStore(embeddings=object())  # 벡터는 이미 계산함 (DB 넣기만)
    store.replace_all(chunks, vecs)  # 이 봇 조각만 지우고 다시
    print(f"완료: {len(chunks)}조각 → chatbot.chunk (bot={config.BOT_NAME}, chunk_version={config.CHUNK_VERSION}, DB {store.count()}행)")


if __name__ == "__main__":
    main()
