"""공공 봇 색인: 공공 PDF → 머리말 · 꼬리말 지우기 → (글자 적은 쪽만 OCR) → 800/100 → 앞에 [문서 제목] → KURE-v1 → Chroma.

실행 (레포 맨 위에서):
    python v-public-temp1/ingest.py          # 처음부터 다시 만든다 (이 봇 컬렉션만)
문서는 먼저 받아 두기:
    hf download marker-agent/marker-rag-dec2026-public --repo-type dataset --local-dir data/hf/marker-rag-dec2026-public
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from textprep import chunk_id, norm, ocr_new_lines, repeated_lines, strip_lines, with_title  # noqa: E402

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


def read_pdf(pdf: Path) -> list[dict]:
    """쪽마다 {page, text, ocr_text}. 머리말 · 꼬리말은 지운 뒤."""
    from pypdf import PdfReader

    raw = [p.extract_text() or "" for p in PdfReader(str(pdf)).pages]
    drop = repeated_lines(raw)
    pages = []
    for i, text in enumerate(raw, start=1):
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
    chunks, seen = [], set()
    for pdf in pdfs:
        for p in read_pdf(pdf):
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
    from retrieval import load_store

    chunks = build_chunks()
    store = load_store()
    store.reset_collection()  # 이 봇 컬렉션만 지우고 다시
    for i in range(0, len(chunks), 64):
        batch = chunks[i:i + 64]
        store.add_documents(batch, ids=[d.id for d in batch])
    ocr_n = sum(d.metadata["ocr"] for d in chunks)
    print(f"완료: {len(chunks)}조각 (OCR {ocr_n}) → {config.CHROMA_DIR} / {config.COLLECTION}")


if __name__ == "__main__":
    main()
