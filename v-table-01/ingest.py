"""장르 문서 색인: 장르 PDF → PyMuPDF (표는 따로) → 머리말 · 꼬리말 지우기 → 800/100 → KURE-v1 → Postgres chatbot.chunk.

- 쪽마다 PyMuPDF find_tables로 표를 찾는다 (2행 · 2열 이상). 표는 마크다운 표로 바꿔 chunk_type '표' 조각으로,
  표 밖 글은 '문단' 조각으로 넣는다. 봇은 chunk_type으로 표 조각을 골라 다룰 수 있다.
- 표 조각은 행 중간에서 자르지 않고 조각마다 머리 행을 붙인다 (한 행이 800자를 넘으면 그 행만으로 한 조각, KURE는 8192토큰까지 읽음).
  목차 점선 · 빈 칸 줄바꿈은 지운다. 순서는 쪽마다 글 조각 → 표 조각 → 그림 조각.
- 그림: get_image_info(이미지)와 get_drawings(도표 선 · 면을 합친 덩어리)로 자리를 찾는다. 쪽 면적 5% 이하(로고 · 아이콘),
  90% 이상(쪽 배경 · 테두리, 합치기 전에 뺌), 글이 30% 넘게 덮은 도표 덩어리(글 상자), 표 영역과 겹치는 것, 표지(1쪽)는 뺀다. 내용은 그림 안 글 + 위아래 40pt 안 글(캡션 · 제목),
  chunk_type '그림'.
- 그림 속 글 (버전 4): 그림 영역만 잘라 RapidOCR(PP-OCRv5 mobile 한국어)로 읽고, 쪽 글자층에 없는 줄만 FIG_OCR_MARK 줄 아래에 붙인다.
  OCR 글이 들어간 그림 조각은 id가 o. 주변 글도 OCR 글도 없는 그림은 조각을 안 만든다. OCR 결과는 data/ocr-cache/에 저장해 다시 안 돌린다.
- 그림 밖 쪽 전체 OCR은 안 한다 (글자 100자 미만 쪽 24개 중 14개가 표지, 시험지 정답 쪽과 안 겹침).
- documents.csv의 rag_exclude_pages는 색인하지 않는다 (교육 공식 Q&A 쪽).
- 장르는 GENRE 환경변수 또는 --genre (all = 4개). 다시 넣으면 그 장르 조각만 바뀐다.
- 똑같은 조각은 같은 쪽 안에서만 하나로 줄인다 (채점은 (source, page)로 맞춰서, 다른 쪽에 같은 글이 있어도 그 쪽 조각을 남긴다).

실행 (레포 맨 위에서):
    python v-table-01/ingest.py --genre finance   # 그 장르를 처음부터 다시 만든다 (이 봇 · 이 장르 · 이 chunk_version 조각만). 임베딩은 캐시해서 멈춰도 이어서 함
    python v-table-01/ingest.py --genre all --dry-run  # DB에 안 넣고 조각만 data/chunks/v-table-01-<장르>.jsonl로
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-<장르> --repo-type dataset --local-dir data/hf/marker-rag-dec2026-<장르>
"""

from __future__ import annotations

import argparse
import csv
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config
from textprep import (
    chunk_id,
    clean_table,
    exclude_pages,
    figure_content,
    near_text,
    norm,
    ocr_new_lines,
    ocr_usable,
    pick_figures,
    repeated_lines,
    split_table,
    strip_lines,
)


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text, tables, figures}. text는 표 밖 글 (머리말 · 꼬리말 지운 뒤), tables는 마크다운 표 목록,
    figures는 그림마다 그 주변 글."""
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
            pages.append({"page": i, "text": "\n".join(text), "tables": [clean_table(t.to_markdown()) for t in found],
                          "figures": read_figures(page, i, [tuple(b) for b in boxes], pdf)})
    drop = repeated_lines([p["text"] for p in pages], min_pages=config.MIN_PAGES_FOR_REPEAT)
    for p in pages:
        p["text"] = strip_lines(p["text"], drop)
        figs = []
        for near, ocr in p["figures"]:  # 그림 주변 글의 머리말 · 쪽 번호도 지운다
            text, has_ocr = figure_content(strip_lines(near, drop), ocr, config.CHUNK_SIZE)
            if norm(text):
                figs.append((text, has_ocr))
        p["figures"] = figs
    return [p for p in pages if p["page"] not in skip]


_ocr = None


def ocr_clip(page, rect: tuple, pdf: Path, page_no: int) -> str:
    """그림 영역만 잘라 RapidOCR로 읽는다. 결과는 data/ocr-cache/에 저장해 다시 안 돌림."""
    global _ocr
    x0, y0, x1, y1 = (round(v) for v in rect)
    cache = config.OCR_CACHE / f"{pdf.stem}-p{page_no}-{x0}_{y0}_{x1}_{y1}.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    import pymupdf
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    if _ocr is None:
        v, mt = OCRVersion.PPOCRV5, ModelType.MOBILE  # 기본 모델은 중국어라 한국어 인식 모델로
        _ocr = RapidOCR(params={"Det.ocr_version": v, "Det.model_type": mt, "Rec.ocr_version": v,
                                "Rec.model_type": mt, "Rec.lang_type": LangRec.KOREAN})
    png = page.get_pixmap(clip=pymupdf.Rect(rect), dpi=config.FIG_OCR_DPI).tobytes("png")
    text = "\n".join(_ocr(png).txts or [])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def read_figures(page, page_no: int, tables: list[tuple], pdf: Path) -> list[tuple[str, str]]:
    """쪽 안 그림 · 도표마다 (주변 글, 그림 속에만 있는 OCR 글). 주변 글은 그림 안 글 + 위아래 캡션 · 제목."""
    if page_no in config.FIG_SKIP_PAGES:
        return []
    from textprep import drop_page_frames, merge_rects, overlap, text_ratio

    images = [tuple(x["bbox"]) for x in page.get_image_info()]
    # 표 칸 선은 합치기 전에 뺀다 (안 빼면 표 옆 도표가 표와 한 덩어리가 되어 같이 빠짐)
    lines = [tuple(d["rect"]) for d in page.get_drawings()]
    lines = [r for r in drop_page_frames(lines, tuple(page.rect), config.FIG_MAX_RATIO) if not any(overlap(r, t) > 0 for t in tables)]
    blocks = [(b[0], b[1], b[2], b[3], re.sub(r"(?:\s*\.){4,}\s*", " ", b[4])) for b in page.get_text("blocks") if b[6] == 0]
    boxes = [b[:4] for b in blocks]
    # 도표 덩어리 중 글이 꽉 찬 것은 글 상자라서 뺀다 (커머스 12/17 확인: 도표 후보 대부분이 ※ 안내 상자 · 머리 띠)
    drawings = [r for r in merge_rects(lines, gap=config.FIG_DRAW_GAP) if text_ratio(r, boxes) <= config.FIG_DRAW_MAX_TEXT]
    figs = pick_figures(images + drawings, tuple(page.rect), tables, min_ratio=config.FIG_MIN_RATIO,
                        max_ratio=config.FIG_MAX_RATIO, table_overlap=config.FIG_TABLE_OVERLAP)
    page_text = "\n".join(b[4] for b in blocks)
    out = []
    for f in sorted(figs, key=lambda r: (r[1], r[0])):
        near = near_text(f, blocks, margin=config.FIG_TEXT_MARGIN)
        ocr = ocr_new_lines(ocr_clip(page, f, pdf, page_no), page_text) if config.FIG_OCR else ""
        if not ocr_usable(ocr, config.FIG_OCR_MIN_CHARS, config.FIG_OCR_MIN_WORD_RATIO):
            ocr = ""  # 짧거나 기호뿐인 OCR은 안 붙이고 그림 조각을 c로 둔다
        if norm(near) or norm(ocr):
            out.append((near, ocr))
    return out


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
        n_kind = {"표": 0, "그림": 0}
        for p in read_pdf(pdf, skip):
            seen: set[tuple] = set()  # 쪽 안 · 같은 종류 안에서만 중복 줄이기 (그림 주변 글이 문단과 같아도 그림 조각은 남김)
            pieces = [(s, "문단") for s in splitter.split_text(p["text"]) if norm(s)]
            pieces += [(s, "표") for md in p["tables"] for s in split_table(md, config.CHUNK_SIZE) if norm(s)]
            pieces = [(s, kind, False) for s, kind in pieces] + [(s, "그림", ocr) for s, ocr in p["figures"]]
            seq = 0
            for piece, kind, ocr in pieces:
                if (kind, norm(piece)) in seen:
                    continue
                seen.add((kind, norm(piece)))
                seq += 1
                if kind in n_kind:
                    n_kind[kind] += 1
                chunks.append({"chunk_id": chunk_id(row["doc_id"], p["page"], seq, ocr=ocr), "source": row["file_name"],
                               "page": p["page"], "domain": config.DOMAIN, "chunk_type": kind, "content": piece})
        print(f"  {row['file_name']}: 누적 {len(chunks)}조각 (이 문서 표 {n_kind['표']} · 그림 {n_kind['그림']})", flush=True)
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
    ap.add_argument("--genre", choices=(*config.GENRES, "all"), help="색인할 장르 (기본 GENRE 환경변수, all = 4개 차례로)")
    args = ap.parse_args()
    for genre in (config.GENRES if args.genre == "all" else [args.genre or config.GENRE]):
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
    print(f"완료: {len(chunks)}조각 → chatbot.chunk (bot={config.BOT_NAME}, genre={config.GENRE}, chunk_version={config.CHUNK_VERSION}, DB {store.count()}행)")


if __name__ == "__main__":
    main()
