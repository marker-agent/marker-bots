"""색인에 쓰는 글 다듬기 함수. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다."""

from __future__ import annotations

import re
from collections import Counter

# 문장 끝에서 자른다 (겹침 없이 자르므로 문장 가운데서 끊기지 않게). 앞 것부터 써 보고, 조각이 크면 다음 것으로
SEPARATORS = ["\n\n", "다.\n", "다. ", ".\n", ". ", "\n", " ", ""]


def norm(text: str) -> str:
    """비교용: 공백을 하나로."""
    return re.sub(r"\s+", " ", text).strip()


def clean_page(text: str) -> str:
    """pypdf 글자 다듬기: NUL 글자(DB가 못 받음, FIN-D08) · 목차 점선 지우기."""
    return re.sub(r"(?:\s*\.){4,}\s*", " ", (text or "").replace("\x00", ""))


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


PAGE_NO = re.compile(r"\s*-?\s*\d+\s*-?\s*")


def strip_lines(text: str, drop: set[str]) -> str:
    """drop에 있는 줄을 지우고, 쪽 번호 모양(숫자만 있는 줄)은 쪽 첫 줄 · 끝 줄일 때만 지운다.

    가운데 있는 숫자만 있는 줄은 표 숫자 칸이라 남긴다 (PUB-D03 17쪽 `목욕장업의 영업시설 / 100 / 이하 / 50 …`).
    """
    lines = [line for line in text.strip().splitlines() if not norm(line) or norm(line) not in drop]
    while lines and not norm(lines[0]):
        lines.pop(0)
    while lines and not norm(lines[-1]):
        lines.pop()
    for end in (0, -1):
        if lines and PAGE_NO.fullmatch(lines[end]):
            lines.pop(end)
    return "\n".join(lines).strip()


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
    """'FIN-D03' → 'fin03' (팀 청크 형식)."""
    return doc_id.lower().replace("-d", "")


def chunk_id(doc_id: str, page: int, seq: int) -> str:
    """팀 청크 형식: fin03-p12-c1. OCR을 안 해서 -o 조각은 없다."""
    return f"{doc_key(doc_id)}-p{page}-c{seq}"


def split_page(text: str, size: int, seps: list[str] | None = None) -> list[str]:
    """한 쪽 글을 size자 이하 조각으로, 겹침 없이, 문장 끝(SEPARATORS 순서)에서 자른다.

    langchain RecursiveCharacterTextSplitter(chunk_overlap=0, keep_separator='end')와 같은 생각을
    라이브러리 없이 (테스트 · 결과가 라이브러리 버전에 따라 안 바뀌게). 빈 조각은 버린다.
    """
    text = text.strip()
    if not text:
        return []
    if len(text) <= size:
        return [text]
    seps = SEPARATORS if seps is None else seps
    for i, sep in enumerate(seps):
        if sep and sep not in text:
            continue
        parts = _split_keep_end(text, sep)
        out: list[str] = []
        buf = ""
        for part in parts:
            if len(part) > size:  # 이 구분자로는 너무 큰 덩어리: 모아 둔 것을 내고 다음 구분자로 다시 자른다
                if buf.strip():
                    out.append(buf.strip())
                buf = ""
                out.extend(split_page(part, size, seps[i + 1:]))
            elif len(buf) + len(part) <= size:
                buf += part
            else:
                if buf.strip():
                    out.append(buf.strip())
                buf = part
        if buf.strip():
            out.append(buf.strip())
        return [c for c in out if norm(c)]
    return [text[s:s + size] for s in range(0, len(text), size)]  # 구분자를 다 써도 크면 글자 수로


def _split_keep_end(text: str, sep: str) -> list[str]:
    """sep 뒤에서 자르고 sep은 앞 조각 끝에 남긴다. sep이 ''이면 한 글자씩."""
    if not sep:
        return list(text)
    pieces = text.split(sep)
    return [p + sep for p in pieces[:-1]] + ([pieces[-1]] if pieces[-1] else [])
