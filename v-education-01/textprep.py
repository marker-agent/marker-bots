"""색인 · 답 정리에 쓰는 함수. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다."""

from __future__ import annotations

import re
from collections import Counter

IRRELEVANT = "관련 없음"


def norm(text: str) -> str:
    """비교용: 공백을 하나로."""
    return re.sub(r"\s+", " ", text).strip()


def repeated_lines(pages: list[str], ratio: float = 0.5) -> set[str]:
    """한 문서의 쪽 절반 이상에 똑같이 나오는 줄(머리말 · 꼬리말 · 쪽 번호 모양) 모음."""
    counts: Counter[str] = Counter()
    for text in pages:
        counts.update({norm(line) for line in text.splitlines() if norm(line)})
    need = max(2, int(len(pages) * ratio + 0.5))
    return {line for line, n in counts.items() if n >= need}


def strip_lines(text: str, drop: set[str]) -> str:
    """drop에 있는 줄과 쪽 번호만 있는 줄을 지운다."""
    keep = [line for line in text.splitlines() if norm(line) not in drop and not re.fullmatch(r"\s*-?\s*\d+\s*-?\s*", line)]
    return "\n".join(keep).strip()


def ocr_new_lines(ocr_text: str, pdf_text: str) -> str:
    """OCR 줄 중 pypdf 글자에 이미 있는 줄은 뺀다 (공백 · 쉼표 무시)."""
    squash = lambda s: re.sub(r"[\s,]", "", s)  # noqa: E731
    have = squash(pdf_text)
    return "\n".join(line for line in ocr_text.splitlines() if squash(line) and squash(line) not in have)


def exclude_pages(spec: str) -> set[int]:
    """documents.csv rag_exclude_pages: '49-57' · '11-12' · '3,5-6' · '' → 쪽 번호 모음."""
    pages: set[int] = set()
    for part in re.split(r"[,\s]+", spec or ""):
        if not part:
            continue
        a, _, b = part.partition("-")
        pages.update(range(int(a), int(b or a) + 1))
    return pages


def doc_key(doc_id: str) -> str:
    """'EDU-D06' → 'edu06' (팀 청크 형식)."""
    return doc_id.lower().replace("-d", "")


def chunk_id(doc_id: str, page: int, seq: int, ocr: bool = False) -> str:
    """팀 청크 형식: edu06-p12-c1 (OCR 조각은 -o1)."""
    return f"{doc_key(doc_id)}-p{page}-{'o' if ocr else 'c'}{seq}"


def is_irrelevant(summary: str) -> bool:
    """map 요약이 '관련 없음'인가 (앞뒤 기호 · 마침표 무시)."""
    s = re.sub(r"^[\s\[\]\d.:)-]*", "", summary or "").strip().rstrip(".")
    return not s or s.startswith(IRRELEVANT)


def format_notes(notes: list[dict]) -> str:
    """map 요약을 번호 순으로: '[3] (EDU-D03 … 68쪽) 요약'. 번호는 코드가 붙인다 (작은 모델은 번호를 자주 틀림)."""
    rows = sorted(notes, key=lambda x: x["n"])
    return "\n".join(f"[{x['n']}] ({x['source']} {x['page']}쪽) {x['summary']}" for x in rows if not is_irrelevant(x["summary"]))
