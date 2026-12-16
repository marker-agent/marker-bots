"""색인에 쓰는 글 다듬기 함수. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다."""

from __future__ import annotations

import re
from collections import Counter


def norm(text: str) -> str:
    """비교용: 공백을 하나로."""
    return re.sub(r"\s+", " ", text).strip()


def repeated_lines(pages: list[str], ratio: float = 0.5, min_pages: int = 5) -> set[str]:
    """한 문서의 쪽 절반 이상에 똑같이 나오는 줄(머리말 · 꼬리말 · 쪽 번호 모양) 모음.

    쪽이 min_pages보다 적으면 빈 모음 (짧은 문서는 두 쪽에만 나와도 걸려서 내용 줄이 지워짐).
    """
    if len(pages) < min_pages:
        return set()
    counts: Counter[str] = Counter()
    for text in pages:
        counts.update({norm(line) for line in text.splitlines() if norm(line)})
    need = max(2, int(len(pages) * ratio + 0.5))
    return {line for line, n in counts.items() if n >= need}


def strip_lines(text: str, drop: set[str]) -> str:
    """drop에 있는 줄과 쪽 번호만 있는 줄을 지운다."""
    keep = [line for line in text.splitlines() if norm(line) not in drop and not re.fullmatch(r"\s*-?\s*\d+\s*-?\s*", line)]
    return "\n".join(keep).strip()


def exclude_pages(spec: str) -> set[int]:
    """documents.csv rag_exclude_pages: '49-57' · '3,5-6' · '' → 쪽 번호 모음."""
    pages: set[int] = set()
    for part in re.split(r"[,\s]+", spec or ""):
        if not part:
            continue
        a, _, b = part.partition("-")
        pages.update(range(int(a), int(b or a) + 1))
    return pages


def doc_key(doc_id: str) -> str:
    """'COM-D15' → 'com15' (팀 청크 형식)."""
    return doc_id.lower().replace("-d", "")


def chunk_id(doc_id: str, page: int, seq: int) -> str:
    """팀 청크 형식: com15-p12-c1. 이 봇은 OCR을 안 해서 -o 조각이 없다."""
    return f"{doc_key(doc_id)}-p{page}-c{seq}"
