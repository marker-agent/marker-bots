"""표 · 이미지 쪽 글자 뽑기 비교: pypdf(지금) · pypdfium2 · RapidOCR(로컬 OCR) · Gemini(VLM).

봇 · MARKER의 표 · 이미지 읽기에 쓸 도구를 고르려고 잰다 (영동님 요청 12/10, 12/13까지). 자세한 건 README.md.

- 쪽: 공개 질문 중 context_type이 table · image인 질문의 정답 쪽 (봉인 질문은 안 씀)
  - finance: 금융 공통 30(공개 튜닝) 15쪽
  - public · commerce: Allganize 공공 · 커머스 질문 (data/hf/<장르>/, MIT). public p09는 쪽 번호가 1쪽 밀려서 뺀다
- 잼: 정답 속 숫자 · 단어가 뽑은 글에 몇 % 들어 있나 (공백 · 쉼표 무시, 숫자 뒤 % 떼고, 2023은 '23도 인정), 쪽당 시간, Gemini 토큰
- 봇 · common/은 안 바꾼다. 결과는 data/ocr-compare/ (git 제외)

실행 (레포 맨 위에서):
    python experiments/ocr/compare_ocr.py                       # 네 방식 다
    python experiments/ocr/compare_ocr.py --methods pypdf rapidocr
    python experiments/ocr/compare_ocr.py --genres finance public commerce
GOOGLE_API_KEY는 .env에서 읽는다 (gemini 방식만 필요).
"""

from __future__ import annotations

import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
GENRES = {  # 장르: (질문 파일, PDF 폴더)
    "finance": (ROOT / "data/allganize/finance/questions_finance.jsonl", ROOT / "data/allganize/finance/pdfs"),
    "public": (ROOT / "data/hf/public/questions_public.jsonl", ROOT / "data/hf/public/pdfs"),
    "commerce": (ROOT / "data/hf/commerce/questions_commerce.jsonl", ROOT / "data/hf/commerce/pdfs"),
}
SKIP_FILES = {"외교부-2024년 앙골라개황(저).pdf"}  # p09: 받은 PDF가 47쪽(원본 48쪽)이라 정답 쪽이 밀림
OUT = ROOT / "data" / "ocr-compare"
CACHE = OUT / "cache"
DPI = 200
GEMINI_MODEL = "gemini-3.5-flash-lite"
PROMPT = (
    "이 PDF 한 쪽의 내용을 빠짐없이 한국어 텍스트로 옮겨 적어 주세요.\n"
    "- 본문 글자는 그대로 옮겨요.\n"
    "- 표는 마크다운 표로 옮기고, 칸의 숫자 · 단위를 그대로 적어요.\n"
    "- 그래프 · 그림은 제목, 축 이름, 범례, 보이는 숫자 값을 글로 적어요.\n"
    "- 없는 내용을 지어내지 말고, 설명이나 요약은 붙이지 마세요."
)


def norm(s: str) -> str:
    return re.sub(r"[\s,]", "", s)


def has_token(t: str, body: str) -> bool:
    """쪽 글에 정답 조각이 있나. 표는 단위를 머리에 적어서 숫자 뒤 %는 떼고, 2023은 '23 꼴도 인정."""
    t = t.rstrip("%")
    if t in body:
        return True
    return bool(re.fullmatch(r"20\d\d", t)) and ("'" + t[2:] in body or "’" + t[2:] in body)


def answer_tokens(ans: str) -> list[str]:
    """정답에서 확인할 조각: 숫자(소수 · % 포함)와 3글자 이상 한글 단어."""
    toks = re.findall(r"\d[\d,]*(?:\.\d+)?%?|[가-힣]{3,}", ans)
    out = []
    for t in toks:
        t = norm(t)
        if len(t) >= 2 and t not in out:
            out.append(t)
    return out


def load_pages(genres: list[str]) -> list[dict]:
    pages = []
    for g in genres:
        qpath, pdfs = GENRES[g]
        for l in open(qpath, encoding="utf-8"):
            q = json.loads(l)
            if q["context_type"] in ("table", "image") and q["target_file_name"] not in SKIP_FILES:
                pages.append({"genre": g, "qid": q["qid"], "type": q["context_type"],
                              "file": pdfs / q["target_file_name"], "page": int(q["target_page_no"]),
                              "tokens": answer_tokens(q["target_answer"])})
    return pages


def render_png(file: str, page: int) -> bytes:
    import io

    import pypdfium2 as pdfium  # PyMuPDF는 AGPL이라 MIT로 옮겨 쓸 수 있는 pdfium을 쓴다
    doc = pdfium.PdfDocument(file)
    try:
        img = doc[page - 1].render(scale=DPI / 72).to_pil()
    finally:
        doc.close()
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def run_pypdf(file, page, _ctx):
    from pypdf import PdfReader
    return PdfReader(file).pages[page - 1].extract_text() or "", {}


def run_pdfium(file, page, _ctx):
    import pypdfium2 as pdfium
    doc = pdfium.PdfDocument(file)
    try:
        return doc[page - 1].get_textpage().get_text_range(), {}
    finally:
        doc.close()


def run_rapidocr(file, page, ctx):
    if "ocr" not in ctx:
        # 기본 모델은 중국어라 한글을 못 읽는다 → PP-OCRv5 mobile 한국어 인식 모델
        from rapidocr import LangRec, ModelType, OCRVersion, RapidOCR
        v, mt = OCRVersion.PPOCRV5, ModelType.MOBILE
        ctx["ocr"] = RapidOCR(params={"Det.ocr_version": v, "Det.model_type": mt, "Rec.ocr_version": v,
                                      "Rec.model_type": mt, "Rec.lang_type": LangRec.KOREAN})
    return "\n".join(ctx["ocr"](render_png(file, page)).txts or []), {}


def run_gemini(file, page, ctx):
    if "client" not in ctx:
        from google import genai
        ctx["client"] = genai.Client(api_key=os.environ["GOOGLE_API_KEY"])
    from google.genai import types
    resp = ctx["client"].models.generate_content(
        model=GEMINI_MODEL,
        contents=[types.Part.from_bytes(data=render_png(file, page), mime_type="image/png"), PROMPT],
        config=types.GenerateContentConfig(temperature=0),
    )
    u = resp.usage_metadata
    return resp.text or "", {"input_tokens": u.prompt_token_count, "output_tokens": u.candidates_token_count}


METHODS = {"pypdf": run_pypdf, "pdfium": run_pdfium, "rapidocr": run_rapidocr, "gemini": run_gemini}


def main() -> None:
    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    ap = argparse.ArgumentParser()
    ap.add_argument("--methods", nargs="+", default=list(METHODS), choices=list(METHODS))
    ap.add_argument("--genres", nargs="+", default=["finance"], choices=list(GENRES))
    args = ap.parse_args()

    pages = load_pages(args.genres)
    CACHE.mkdir(parents=True, exist_ok=True)
    rows = []
    for m in args.methods:
        ctx: dict = {}
        for p in pages:
            key = CACHE / f"{m}__{p['qid']}.json"
            if key.exists():
                rec = json.loads(key.read_text(encoding="utf-8"))
            else:
                t0 = time.perf_counter()
                try:
                    text, extra = METHODS[m](p["file"], p["page"], ctx)
                    err = None
                except Exception as e:  # 한 쪽이 실패해도 나머지는 잰다
                    text, extra, err = "", {}, f"{type(e).__name__}: {str(e)[:200]}"
                rec = {"text": text, "sec": round(time.perf_counter() - t0, 2), "error": err, **extra}
                if not err:
                    key.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
            body = norm(rec["text"])
            found = sum(has_token(t, body) for t in p["tokens"])
            nums = [t for t in p["tokens"] if t[0].isdigit()]
            rows.append({"method": m, "genre": p["genre"], "qid": p["qid"], "type": p["type"], "chars": len(rec["text"]),
                         "found": found, "total": len(p["tokens"]), "all": found == len(p["tokens"]),
                         "num_found": sum(has_token(t, body) for t in nums), "num_total": len(nums),
                         "sec": rec["sec"], "error": rec.get("error"),
                         "input_tokens": rec.get("input_tokens"), "output_tokens": rec.get("output_tokens")})
            print(f"  {m:<8} {p['qid']} {p['type']:<5} {found}/{len(p['tokens'])} {rec['sec']:>6}s"
                  + (f"  ERR {rec['error']}" if rec.get("error") else ""), flush=True)

    for g in args.genres + (["all"] if len(args.genres) > 1 else []):
        n = len({r["qid"] for r in rows if g == "all" or r["genre"] == g})
        print(f"\n[{g}] {n}쪽\n방식      | 유형  | 정답 조각(숫자+단어) | 정답 숫자만     | 쪽당 초")
        for m in args.methods:
            for typ in ("table", "image", "all"):
                rs = [r for r in rows if r["method"] == m and (g == "all" or r["genre"] == g)
                      and (typ == "all" or r["type"] == typ)]
                f, t = sum(r["found"] for r in rs), sum(r["total"] for r in rs)
                nf, nt = sum(r["num_found"] for r in rs), sum(r["num_total"] for r in rs)
                print(f"{m:<9} | {typ:<5} | {f:>3}/{t:<3} {f / max(t, 1):>5.0%}        | {nf:>3}/{nt:<3} {nf / max(nt, 1):>5.0%}"
                      f" | {sum(r['sec'] for r in rs) / max(len(rs), 1):.1f}")
    g = [r for r in rows if r["method"] == "gemini" and r["input_tokens"]]
    if g:
        print(f"\ngemini 토큰 합계: 입력 {sum(r['input_tokens'] for r in g)} · 출력 {sum(r['output_tokens'] or 0 for r in g)} ({len(g)}쪽)")

    OUT.joinpath("results").mkdir(parents=True, exist_ok=True)
    out = OUT / "results" / f"{datetime.now():%Y%m%d-%H%M%S}.json"
    out.write_text(json.dumps({"genres": args.genres, "dpi": DPI, "gemini_model": GEMINI_MODEL, "rows": rows}, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"\n저장: {out.relative_to(ROOT)}")


if __name__ == "__main__":
    sys.exit(main())
