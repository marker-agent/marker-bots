"""색인 · 검색에 쓰는 글 다듬기 함수. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다."""

from __future__ import annotations

import re
from collections import Counter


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


def doc_number(file_name: str) -> int:
    """'PUB-D08 소음ㆍ진동.pdf' → 8."""
    m = re.search(r"D(\d+)", file_name)
    return int(m.group(1)) if m else 0


def doc_title(file_name: str) -> str:
    """'PUB-D08 소음ㆍ진동.pdf' → '소음ㆍ진동'."""
    stem = re.sub(r"\.pdf$", "", file_name, flags=re.I)
    return re.sub(r"^[A-Z]+-D\d+\s*", "", stem).strip() or stem


def with_title(file_name: str, text: str) -> str:
    """조각 앞에 문서 제목을 붙인다: '[소음ㆍ진동] 본문'. 어느 제도 얘기인지 검색에 잡히게."""
    return f"[{doc_title(file_name)}] {text}"


def doc_key(file_name: str) -> str:
    """'PUB-D08 소음ㆍ진동.pdf' → 'pub08' (doc_id 소문자, -d 빼고). 앞 3글자가 장르."""
    m = re.match(r"([A-Za-z]+)-D(\d+)", file_name)
    return f"{m.group(1).lower()}{int(m.group(2)):02d}" if m else f"pub{doc_number(file_name):02d}"


def chunk_id(file_name: str, page: int, seq: int, ocr: bool = False) -> str:
    """팀 청크 형식 모양: pub08-p23-c1 (OCR 조각은 -o1). 앞 3글자가 장르 (com · fin · pub · edu)."""
    return f"{doc_key(file_name)}-p{page}-{'o' if ocr else 'c'}{seq}"


def exclude_pages(spec: str) -> set[int]:
    """documents.csv rag_exclude_pages: '49-57' · '11-12' · '3,5-6' · '' → 쪽 번호 모음 (교육 공식 Q&A 쪽)."""
    pages: set[int] = set()
    for part in re.split(r"[,\s]+", spec or ""):
        if part:
            a, _, b = part.partition("-")
            pages.update(range(int(a), int(b or a) + 1))
    return pages


def rrf_fuse(rankings: list[list[str]], k: int = 60) -> list[str]:
    """여러 검색의 순위(조각 id 목록)를 RRF로 합친다. 점수가 같으면 먼저 나온 순서."""
    scores: dict[str, float] = {}
    for ranking in rankings:
        for rank, doc_id in enumerate(ranking, start=1):
            scores[doc_id] = scores.get(doc_id, 0.0) + 1.0 / (k + rank)
    return sorted(scores, key=lambda d: -scores[d])
