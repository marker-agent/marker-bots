"""모범생 봇 색인: PDF → 머리말 · 꼬리말 지우기 → (글자 적은 쪽만 OCR) → 800/100 → 앞에 [문서 제목] → KURE-v1 → Postgres chatbot.chunk.

4장르(커머스 · 금융 · 공공 · 교육)를 미리 넣어 두고, 봇은 GENRE로 하나를 골라 쓴다 (common/genre.py).
documents.csv의 rag_exclude_pages(교육 공식 Q&A 쪽)는 색인하지 않는다.

실행 (레포 맨 위에서):
    python v-supreme-01/ingest.py --genre commerce   # 한 장르만 (이 봇 · 그 장르 조각만 지우고 다시)
    python v-supreme-01/ingest.py --genre all        # 4장르 차례로 (기본은 GENRE 환경변수, 없으면 공공)
문서는 먼저 받아 두기 (장르마다):
    hf download marker-agent/marker-rag-dec2026-commerce --repo-type dataset --local-dir data/hf/marker-rag-dec2026-commerce
"""

from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from common import genre as genres  # noqa: E402  (config가 레포 맨 위를 sys.path에 넣음)
from textprep import chunk_id, exclude_pages, norm, ocr_new_lines, repeated_lines, strip_lines, with_title  # noqa: E402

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


def read_pdf(pdf: Path, skip: set[int] = frozenset()) -> list[dict]:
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


def build_chunks() -> list:
    from langchain_core.documents import Document
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(
        chunk_size=config.CHUNK_SIZE, chunk_overlap=config.CHUNK_OVERLAP, separators=["\n\n", "\n", " ", ""]
    )
    pdfs = sorted(config.PDF_DIR.glob("*.pdf"))
    if not pdfs:
        raise SystemExit(f"PDF가 없어요: {config.PDF_DIR} (위 docstring의 hf download를 먼저)")
    if not config.DOCS_CSV.exists():  # 없으면 교육 공식 Q&A 쪽까지 색인되니 멈춘다
        raise SystemExit(f"documents.csv가 없어요: {config.DOCS_CSV} (위 docstring의 hf download를 먼저)")
    with config.DOCS_CSV.open(encoding="utf-8") as f:
        skip = {r["file_name"]: exclude_pages(r.get("rag_exclude_pages", "")) for r in csv.DictReader(f)}
    chunks, seen = [], set()
    for pdf in pdfs:
        for p in read_pdf(pdf, skip.get(pdf.name, set())):
            for is_ocr, text in ((False, p["text"]), (True, p["ocr_text"])):
                for seq, piece in enumerate((s for s in splitter.split_text(text) if norm(s)), start=1):
                    if norm(piece) in seen:  # 똑같은 조각은 하나만
                        continue
                    seen.add(norm(piece))
                    cid = chunk_id(pdf.name, p["page"], seq, ocr=is_ocr)
                    chunks.append(Document(id=cid, page_content=with_title(pdf.name, piece), metadata={
                        "chunk_id": cid, "source": pdf.name, "page": p["page"],
                        "domain": config.DOMAIN, "ocr": is_ocr,
                    }))
        print(f"  {pdf.name}: 누적 {len(chunks)}조각", flush=True)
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
