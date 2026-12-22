"""자신감 과잉 봇 색인: 금융 PDF → pypdf 글자 → 머리말 · 꼬리말 지우기 → 400/50 + 문서 제목 → multilingual-e5-large → Postgres chatbot.chunk.

- 기존 봇과 다르게: 임베딩 e5 (다른 봇 KURE-v1, MARKER BGE-m3-ko), 400자 · 겹침 50, 조각 앞에 "[문서 제목]" 한 줄.
- e5는 조각 앞에 "passage: "를 붙여 임베딩한다 (retrieval.E5Embeddings). DB content에는 안 붙인다.
- OCR · 표 처리는 안 한다. 모두 chunk_type '문단'.
- documents.csv의 rag_exclude_pages는 색인하지 않는다 (금융은 지금 없음).
- 똑같은 조각은 같은 쪽 안에서만 하나로 줄인다 (채점은 (source, page)로 맞춰서).

실행 (레포 맨 위에서):
    python v-overconfident-01/ingest.py            # 처음부터 다시 만든다 (이 봇 · 이 chunk_version 조각만). 임베딩은 캐시해서 멈춰도 이어서 함
    python v-overconfident-01/ingest.py --dry-run  # DB에 안 넣고 조각만 data/chunks/v-overconfident-01.jsonl로
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-finance --repo-type dataset --local-dir data/hf/marker-rag-dec2026-finance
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
from common import genre as genres  # noqa: E402  (config가 레포 맨 위를 sys.path에 넣음)
from textprep import (  # noqa: E402
    chunk_id,
    doc_title,
    exclude_pages,
    norm,
    read_vec_cache,
    repeated_lines,
    strip_lines,
    with_title,
)


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text}. 머리말 · 꼬리말은 지운 뒤. 글자가 없는 쪽도 OCR하지 않는다."""
    from pypdf import PdfReader

    raw = [re.sub(r"(?:\s*\.){4,}\s*", " ", (p.extract_text() or "").replace("\x00", "")) for p in PdfReader(str(pdf)).pages]  # NUL 글자 · 목차 점선 (DB가 NUL을 못 받음)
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
        title = doc_title(row["file_name"], row["doc_id"]) if config.TITLE_PREFIX else ""
        empty = 0
        for p in read_pdf(pdf, skip):
            seen: set[str] = set()  # 쪽 안에서만 중복 줄이기
            pieces = [s for s in splitter.split_text(p["text"]) if norm(s)]
            empty += not pieces
            seq = 0
            for piece in pieces:
                if norm(piece) in seen:
                    continue
                seen.add(norm(piece))
                seq += 1
                chunks.append({"chunk_id": chunk_id(row["doc_id"], p["page"], seq), "source": row["file_name"],
                               "page": p["page"], "domain": config.DOMAIN, "chunk_type": "문단",
                               "content": with_title(title, piece)})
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
            cache, bad = read_vec_cache(f)
        if bad:
            print(f"임베딩 캐시: 깨진 줄 {bad}개는 건너뛰고 다시 계산해요", flush=True)
    todo = [c for c in chunks if key(c) not in cache]
    print(f"임베딩: 캐시 {len(chunks) - len(todo)}개 · 새로 {len(todo)}개 ({config.EMBED_MODEL})", flush=True)
    if todo:
        emb = make_embeddings()
        config.VEC_CACHE.parent.mkdir(parents=True, exist_ok=True)
        start = time.time()
        # 지난번에 줄 중간에서 멈췄으면 파일 끝에 줄바꿈이 없다. 그대로 이어 쓰면 새 첫 줄이 깨진 줄에 붙어 같이 깨짐
        if config.VEC_CACHE.exists() and config.VEC_CACHE.stat().st_size:
            with config.VEC_CACHE.open("rb") as f:
                f.seek(-1, 2)
                needs_newline = f.read(1) != b"\n"
            if needs_newline:
                with config.VEC_CACHE.open("a", encoding="utf-8") as f:
                    f.write("\n")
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
    genres.add_arg(ap, allow_all=True)
    args = ap.parse_args()
    for genre in genres.chosen(args.genre, config.GENRE):
        config.set_genre(genre)
        print(f"== {genre} ==", flush=True)
        ingest(args.dry_run)


def ingest(dry_run: bool) -> None:
    chunks = build_chunks()
    ids = [c["chunk_id"] for c in chunks]
    assert len(ids) == len(set(ids)), "chunk_id가 겹쳐요"
    if dry_run:
        config.CHUNKS_OUT.parent.mkdir(parents=True, exist_ok=True)
        with config.CHUNKS_OUT.open("w", encoding="utf-8") as f:
            for c in chunks:
                f.write(json.dumps(c, ensure_ascii=False) + "\n")
        print(f"완료 (dry-run): {len(chunks)}조각 → {config.CHUNKS_OUT}")
        return

    from retrieval import PgStore

    vecs = embed_cached(chunks)
    store = PgStore(embeddings=object())  # 벡터는 이미 계산함 (DB 넣기만)
    store.replace_all(chunks, vecs)  # 이 봇 · 이 장르 조각만 지우고 다시
    print(f"완료: {len(chunks)}조각 → chatbot.chunk (bot={config.BOT_NAME}, genre={config.GENRE}, "
          f"chunk_version={config.CHUNK_VERSION}, DB {store.count()}행)", flush=True)


if __name__ == "__main__":
    main()
