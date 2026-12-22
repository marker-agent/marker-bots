"""교육 봇 색인 (4장르, common/genre.py): PDF → 머리말 · 꼬리말 지우기 → (글자 적은 쪽만 OCR) → 800/100 → KURE-v1 → Postgres chatbot.chunk.

- 문서 제목은 붙이지 않는다 (초 · 중 · 고 기재요령이 검색에서 섞이게. 일부러).
- documents.csv의 rag_exclude_pages(교육 공식 Q&A 쪽)는 색인하지 않는다.
- 똑같은 조각은 같은 문서 안에서만 하나로 줄인다 (D02~D04에 같은 글이 있으면 셋 다 남김).

실행 (레포 맨 위에서):
    python v-verbose-01/ingest.py --genre all       # 4장르 차례로 (장르마다 이 봇 · 그 장르 조각만 지우고 다시)
    python v-verbose-01/ingest.py --genre public    # 한 장르만 (기본은 GENRE 환경변수, 없으면 교육)
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-education --repo-type dataset --local-dir data/hf/marker-rag-dec2026-education
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from common import genre as genres  # noqa: E402  (config가 레포 맨 위를 sys.path에 넣음)
from textprep import chunk_id, exclude_pages, norm, ocr_new_lines, repeated_lines, strip_lines  # noqa: E402

_ocr = None


def ocr_page(pdf: Path, page: int) -> str:
    """RapidOCR(PP-OCRv5 mobile 한국어)로 쪽 하나를 읽는다. 결과는 data/ocr-cache/에 저장해 다시 안 돌림."""
    global _ocr
    cache = config.OCR_CACHE / f"{pdf.stem}-p{page}.txt"
    if cache.exists():
        return cache.read_text(encoding="utf-8")
    import io

    import pypdfium2 as pdfium
    from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR

    if _ocr is None:
        v, mt = OCRVersion.PPOCRV5, ModelType.MOBILE  # 기본 모델은 중국어라 한국어 인식 모델로
        _ocr = RapidOCR(params={"Det.ocr_version": v, "Det.model_type": mt, "Rec.ocr_version": v,
                                "Rec.model_type": mt, "Rec.lang_type": LangRec.KOREAN})
    doc = pdfium.PdfDocument(str(pdf))
    try:
        img = doc[page - 1].render(scale=200 / 72).to_pil()
    finally:
        doc.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    text = "\n".join(_ocr(buf.getvalue()).txts or [])
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(text, encoding="utf-8")
    return text


def read_pdf(pdf: Path, skip: set[int]) -> list[dict]:
    """쪽마다 {page, text, ocr_text}. 머리말 · 꼬리말은 지운 뒤. skip 쪽은 뺀다."""
    from pypdf import PdfReader

    raw = [(p.extract_text() or "").replace("\x00", "") for p in PdfReader(str(pdf)).pages]  # NUL 글자는 DB가 못 받음 (FIN-D08)
    drop = repeated_lines(raw)
    pages = []
    for i, text in enumerate(raw, start=1):
        if i in skip:
            continue
        clean = strip_lines(text, drop)
        ocr_text = ""
        if len(clean) < config.OCR_MIN_CHARS:
            ocr_text = ocr_new_lines(strip_lines(ocr_page(pdf, i), drop), clean)
        pages.append({"page": i, "text": clean, "ocr_text": ocr_text})
    return pages


def documents() -> list[dict]:
    with config.DOCS_CSV.open(encoding="utf-8") as f:
        return list(csv.DictReader(f))


def build_chunks() -> list:
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP, separators=["\n\n", "\n", " ", ""]
    )
    if not config.DOCS_CSV.exists():
        raise SystemExit(f"문서가 없어요: {config.DOC_DIR} (위 docstring의 hf download를 먼저)")
    chunks = []
    for row in documents():
        pdf = config.PDF_DIR / row["file_name"]
        skip = exclude_pages(row.get("rag_exclude_pages", ""))
        seen: set[str] = set()  # 같은 문서 안에서만 겹침 제거
        for p in read_pdf(pdf, skip):
            for is_ocr, text in ((False, p["text"]), (True, p["ocr_text"])):
                for seq, piece in enumerate((s for s in splitter.split_text(text) if norm(s)), start=1):
                    if norm(piece) in seen:
                        continue
                    seen.add(norm(piece))
                    cid = chunk_id(row["doc_id"], p["page"], seq, ocr=is_ocr)
                    chunks.append(Document(id=cid, page_content=piece, metadata={
                        "chunk_id": cid, "source": row["file_name"], "page": p["page"],
                        "domain": config.DOMAIN, "ocr": is_ocr,
                    }))
        print(f"  {row['file_name']}: 누적 {len(chunks)}조각" + (f" (뺀 쪽 {len(skip)})" if skip else ""), flush=True)
    return chunks


def main() -> None:
    from retrieval import PgStore

    ap = argparse.ArgumentParser()
    genres.add_arg(ap, allow_all=True)
    args = ap.parse_args()
    store = None
    for genre in genres.chosen(args.genre, config.GENRE):
        config.set_genre(genre)
        print(f"== {genre} ==", flush=True)
        chunks = build_chunks()
        store = store or PgStore()
        store.replace_all(chunks)  # 이 봇 · 이 장르 조각만 지우고 다시
        ocr_n = sum(d.metadata["ocr"] for d in chunks)
        print(f"완료: {len(chunks)}조각 (OCR {ocr_n}) → chatbot.chunk (bot={config.BOT_NAME}, genre={genre}, "
              f"chunk_version={config.CHUNK_VERSION}, DB {store.count()}행)", flush=True)


if __name__ == "__main__":
    main()
