"""색인에 쓰는 글 다듬기 · 표 자르기 함수. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다."""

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
    """팀 청크 형식: com15-p12-c1. 표 조각도 c (표인지는 chunk_type으로). OCR을 안 해서 -o 조각은 없다."""
    return f"{doc_key(doc_id)}-p{page}-c{seq}"


def clean_table(md: str) -> str:
    """PyMuPDF 마크다운 표 다듬기: 목차 점선(. . . .) · 빈 줄바꿈 칸(<br> <br>) · 빈 머리 칸 이름(Col2)을 지운다."""
    md = re.sub(r"(?:\s*\.){4,}\s*", " ", md)  # 목차 점선
    md = re.sub(r"(?:\s*<br>\s*\.(?=\s*(?:<br>|\|)))+", "", md)  # 칸 안에서 줄마다 쪼개진 점선
    md = re.sub(r"(?:\s*<br>)+\s*(?=\|)", "", md)  # 칸 끝의 빈 줄바꿈
    md = re.sub(r"(?:<br>\s*){2,}", "<br>", md)  # 빈 줄바꿈 여러 개 → 하나
    md = re.sub(r"\|Col\d+(?=\|)", "|", md)  # 머리 행에 PyMuPDF가 채운 칸 이름
    return md.strip()


def split_table(md: str, size: int) -> list[str]:
    """마크다운 표를 size자 안쪽 조각으로. 행 중간에서 자르지 않고, 조각마다 머리 두 줄(머리 행 + |---|)을 붙인다.

    한 행이 혼자 size를 넘으면 그 행은 그대로 한 조각 (자르면 칸 짝이 깨짐).
    머리 행이 size의 1/4보다 길면 (표 제목 · 목차가 머리로 잡힌 것) 제목은 첫 조각의 표 위 글 줄로 빼고,
    머리 행은 칸 수만 맞춘 빈 행(| | |)으로 둔다. 그래야 모든 조각이 마크다운 표로 읽힌다.
    """
    lines = [line for line in md.strip().splitlines() if line.strip()]
    if len("\n".join(lines)) <= size or len(lines) <= 3:
        return ["\n".join(lines)] if lines else []
    head, rows = lines[:2], lines[2:]
    title = ""
    if len(head[0]) > size // 4:
        cells = [c.replace("<br>", " ").strip() for c in head[0].strip("|").split("|")]
        title = " ".join(c for c in cells if c)
        head = ["|" + " |" * head[1].count("---"), head[1]]
    out: list[str] = []
    cur: list[str] = []

    def piece(body: list[str]) -> str:
        pre = [title] if title and not out else []
        return "\n".join(pre + head + body)

    for row in rows:
        if cur and len(piece(cur + [row])) > size:
            out.append(piece(cur))
            cur = []
        cur.append(row)
    if cur:
        out.append(piece(cur))
    return out
