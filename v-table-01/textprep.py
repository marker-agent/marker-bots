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


def chunk_id(doc_id: str, page: int, seq: int, ocr: bool = False) -> str:
    """팀 청크 형식: com15-p12-c1. 표 조각도 c (표인지는 chunk_type으로). OCR 글이 들어간 그림 조각은 o (com01-p12-o3)."""
    return f"{doc_key(doc_id)}-p{page}-{'o' if ocr else 'c'}{seq}"


FIG_OCR_MARK = "[그림 속 글 (OCR)]"  # 그림 조각에서 이 줄 아래가 OCR 글. 봇은 그림 모드에 따라 이 아래를 빼고 LLM에 넘긴다


def ocr_new_lines(ocr_text: str, page_text: str) -> str:
    """OCR 줄 중 쪽 글자층에 이미 있는 줄은 뺀다 (공백 · 쉼표 무시). 그림 속에만 있는 글만 남는다."""
    squash = lambda s: re.sub(r"[\s,]", "", s)  # noqa: E731
    have = squash(page_text)
    return "\n".join(line.strip() for line in ocr_text.splitlines() if squash(line) and squash(line) not in have)


def ocr_usable(ocr: str, min_chars: int, min_word_ratio: float) -> bool:
    """OCR 글을 그림 조각에 붙일 만한가. 띄어쓰기 뺀 글자가 min_chars 이상이고, 그중 한글 · 영문 · 숫자 비율이 min_word_ratio 이상.
    "은생활법령" · "80 / 표" 같은 짧은 조각과 "· | + | ×" 같은 기호 덩어리를 거른다.
    한글 비율로 거르지 않는 건 숫자 · 영문이 대부분인 쓸모 있는 그림(인구 수 도표 · 인증 표지)이 있어서다."""
    text = re.sub(r"\s", "", ocr)
    if len(text) < min_chars:
        return False
    return len(re.findall(r"[0-9A-Za-z가-힣]", text)) / len(text) >= min_word_ratio


def figure_content(near: str, ocr: str, size: int) -> tuple[str, bool]:
    """그림 조각 글과 OCR 글이 들어갔는지: 주변 글 + (있으면) OCR 표시 줄 + 그림 속 글, 모두 size자 안.

    주변 글을 먼저 size자로 자르고, 남은 자리에 OCR 글을 붙인다. 자리가 없어 OCR 글이 한 글자도 못 들어가면
    표시 줄도 안 붙이고 False (조각 id는 c). 주변 글이 길면 OCR 글이 다 잘려 표시 줄만 남던 버그(#102)를 막는다."""
    near, ocr = near.strip()[:size], ocr.strip()
    head = f"{near}\n{FIG_OCR_MARK}\n" if near else f"{FIG_OCR_MARK}\n"
    room = size - len(head)
    if not ocr or room <= 0:
        return near, False
    return head + ocr[:room], True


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


# ── 그림 찾기 (사각형은 (x0, y0, x1, y1) 튜플, PyMuPDF 없이 테스트) ──


def area(r: tuple) -> float:
    return max(0.0, r[2] - r[0]) * max(0.0, r[3] - r[1])


def overlap(a: tuple, b: tuple) -> float:
    """두 사각형이 겹치는 넓이."""
    return area((max(a[0], b[0]), max(a[1], b[1]), min(a[2], b[2]), min(a[3], b[3])))


def merge_rects(rects: list[tuple], gap: float = 5.0) -> list[tuple]:
    """gap 안쪽으로 붙어 있는 사각형을 하나로 합친다 (도표를 이루는 선 · 면 조각을 한 덩어리로)."""
    out = [tuple(r) for r in rects]
    changed = True
    while changed:
        changed = False
        merged: list[tuple] = []
        for r in out:
            for i, m in enumerate(merged):
                if r[0] <= m[2] + gap and m[0] <= r[2] + gap and r[1] <= m[3] + gap and m[1] <= r[3] + gap:
                    merged[i] = (min(m[0], r[0]), min(m[1], r[1]), max(m[2], r[2]), max(m[3], r[3]))
                    changed = True
                    break
            else:
                merged.append(r)
        out = merged
    return out


def drop_page_frames(rects: list[tuple], page_rect: tuple, max_ratio: float = 0.9) -> list[tuple]:
    """쪽 배경(면적 max_ratio 이상)과 쪽 테두리 · 구분선(가로나 세로가 쪽의 max_ratio 이상)을 뺀다.

    합치기 전에 빼야 한다. 안 빼면 배경 · 테두리가 쪽 안 그림을 모두 한 덩어리로 삼킨다."""
    w, h = page_rect[2] - page_rect[0], page_rect[3] - page_rect[1]
    return [r for r in rects
            if area(r) < max_ratio * w * h and r[2] - r[0] < max_ratio * w and r[3] - r[1] < max_ratio * h]


def pick_figures(rects: list[tuple], page_rect: tuple, tables: list[tuple],
                 min_ratio: float = 0.05, max_ratio: float = 0.9, table_overlap: float = 0.3) -> list[tuple]:
    """그림 후보 중 남길 것: 쪽 면적의 min_ratio 이하(로고 · 아이콘)와 max_ratio 이상(쪽 배경 · 테두리),
    표 영역과 table_overlap 넘게 겹치는 것을 뺀다. 서로 겹치는 후보는 합친다."""
    page = area(page_rect)
    keep = []
    for r in merge_rects(drop_page_frames(rects, page_rect, max_ratio), gap=0):
        a = area(r)
        if not a or a <= min_ratio * page or a >= max_ratio * page:
            continue
        if any(overlap(r, t) > table_overlap * a for t in tables):
            continue
        keep.append(r)
    return keep


def text_ratio(r: tuple, text_boxes: list[tuple]) -> float:
    """사각형 안을 글 덩어리가 덮는 비율 (글 상자 · 안내 상자는 높고, 도표는 낮음)."""
    a = area(r)
    return sum(overlap(r, b) for b in text_boxes) / a if a else 0.0


def near_text(fig: tuple, blocks: list[tuple], margin: float = 40.0) -> str:
    """그림 안 글(도표의 축 · 이름표)과 위아래 margin 안의 글(캡션 · 제목)을 위에서 아래 순서로 모은다.

    blocks: (x0, y0, x1, y1, 글). 좌우로 그림과 겹치는 글만 본다."""
    out = []
    for x0, y0, x1, y1, text in sorted(blocks, key=lambda b: (b[1], b[0])):
        if x1 < fig[0] or x0 > fig[2]:
            continue
        if y1 >= fig[1] - margin and y0 <= fig[3] + margin and text.strip():
            out.append(text.strip())
    return "\n".join(out)
