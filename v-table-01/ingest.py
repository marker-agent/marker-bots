"""커머스 문서 색인: 커머스 PDF → PyMuPDF (표는 따로) → 머리말 · 꼬리말 지우기 → 800/100 → KURE-v1 → Postgres chatbot.chunk.

- 쪽마다 PyMuPDF find_tables로 표를 찾는다 (2행 · 2열 이상). 표는 마크다운 표로 바꿔 chunk_type '표' 조각으로,
  표 밖 글은 '문단' 조각으로 넣는다. 봇은 chunk_type으로 표 조각을 골라 다룰 수 있다.
- 표 조각은 행 중간에서 자르지 않고 조각마다 머리 행을 붙인다 (한 행이 800자를 넘으면 그 행만으로 한 조각, KURE는 8192토큰까지 읽음).
  목차 점선 · 빈 칸 줄바꿈은 지운다. 순서는 쪽마다 글 조각 다음에 표 조각.
- 문서 제목은 붙이지 않는다. OCR은 안 한다 (글자 100자 미만 쪽 24개 중 14개가 표지, 시험지 정답 쪽과 안 겹침).
- documents.csv의 rag_exclude_pages는 색인하지 않는다 (커머스는 지금 없음).
- 똑같은 조각은 같은 쪽 안에서만 하나로 줄인다 (채점은 (source, page)로 맞춰서, 다른 쪽에 같은 글이 있어도 그 쪽 조각을 남긴다).

실행 (레포 맨 위에서):
    python v-table-01/ingest.py            # 처음부터 다시 만든다 (이 봇 · 이 chunk_version 조각만). 임베딩은 캐시해서 멈춰도 이어서 함
    python v-table-01/ingest.py --dry-run  # DB에 안 넣고 조각만 data/chunks/v-table-01.jsonl로
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-commerce --repo-type dataset --local-dir data/hf/marker-rag-dec2026-commerce
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from textprep import chunk_id, clean_table, exclude_pages, norm, repeated_lines, split_table, strip_lines  # noqa: E402


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text, tables}. text는 표 밖 글 (머리말 · 꼬리말 지운 뒤), tables는 마크다운 표 목록."""
    import pymupdf

    pages = []
    with pymupdf.open(pdf) as doc:
        for i, page in enumerate(doc, start=1):
            found = [t for t in page.find_tables().tables
                     if t.row_count >= config.TABLE_MIN_ROWS and t.col_count >= config.TABLE_MIN_COLS]
            boxes = [pymupdf.Rect(t.bbox) for t in found]
            text = []
            for b in page.get_text("blocks", sort=True):
                r = pymupdf.Rect(b[:4])
                # 글 덩어리의 절반 넘게 표 안이면 표 쪽에서 읽은 것으로 본다
                if b[6] == 0 and not any((r & box).get_area() > 0.5 * r.get_area() for box in boxes):
                    text.append(re.sub(r"(?:\s*\.){4,}\s*", " ", b[4]).strip())  # 목차 점선
            pages.append({"page": i, "text": "\n".join(text), "tables": [clean_table(t.to_markdown()) for t in found]})
    drop = repeated_lines([p["text"] for p in pages], min_pages=config.MIN_PAGES_FOR_REPEAT)
    for p in pages:
        p["text"] = strip_lines(p["text"], drop)
    return [p for p in pages if p["page"] not in skip]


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
        n_table = 0
        for p in read_pdf(pdf, skip):
            seen: set[str] = set()  # 쪽 안에서만 중복 줄이기
            pieces = [(s, "문단") for s in splitter.split_text(p["text"]) if norm(s)]
            pieces += [(s, "표") for md in p["tables"] for s in split_table(md, config.CHUNK_SIZE) if norm(s)]
            seq = 0
            for piece, kind in pieces:
                if norm(piece) in seen:
                    continue
                seen.add(norm(piece))
                seq += 1
                n_table += kind == "표"
                chunks.append({"chunk_id": chunk_id(row["doc_id"], p["page"], seq), "source": row["file_name"],
                               "page": p["page"], "domain": config.DOMAIN, "chunk_type": kind, "content": piece})
        print(f"  {row['file_name']}: 누적 {len(chunks)}조각 (이 문서 표 조각 {n_table})", flush=True)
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
