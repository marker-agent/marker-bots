"""근거 조각 고르기 결과 반영과 LLM에 넘길 [자료] 준비. 파이썬 기본 기능만 써서 키 · DB 없이 테스트할 수 있다.

- 고르기 반영: 고른 조각을 맨 앞으로 옮기고 나머지는 검색 순위대로 (근거 번호 [n] = sources의 n번째).
- 준비: 표 조각은 TABLE_MODE, 그림 조각은 FIGURE_MODE대로 바꾼다 (일부러 틀리게). 고른 조각이 표 · 그림이어도 똑같이 망가뜨린다.
"""

from __future__ import annotations

import hashlib
import re

from textprep import FIG_OCR_MARK

TABLE_MODES = ("keep", "flatten", "column", "shift")
FIGURE_MODES = ("caption", "garble", "ocr")
NUMBER = re.compile(r"\d[\d,.]*")
NONE = "없음"  # 고르기: 5개 중 답이 든 조각이 없음


def choices(n: int) -> list[str]:
    """고를 수 있는 값: "1" … "n", "없음"."""
    return [str(i) for i in range(1, n + 1)] + [NONE]


def put_first(hits: list[dict], pick: str) -> list[dict]:
    """고른 조각("1"~"n")을 맨 앞으로. "없음" · 이상한 값이면 검색 순위 그대로."""
    if not pick.isdigit() or not 1 <= int(pick) <= len(hits):
        return list(hits)
    i = int(pick) - 1
    return [hits[i], *hits[:i], *hits[i + 1:]]


def table_cells(md: str) -> tuple[list[str], list[list[str]]]:
    """마크다운 표 조각 → (표 밖 줄, 행마다 칸 목록). 구분선(|---|)은 뺀다. 칸 안 <br>은 띄어쓰기로."""
    outside, rows = [], []
    for line in md.splitlines():
        s = line.strip()
        if not (s.startswith("|") and s.endswith("|")):
            if s:
                outside.append(s)
            continue
        cells = [" ".join(c.replace("<br>", " ").split()) for c in s[1:-1].split("|")]
        if all(set(c) <= set("-: ") for c in cells):
            continue
        rows.append(cells)
    return outside, rows


def transform_table(md: str, mode: str) -> str:
    """표 조각 글을 TABLE_MODE대로 바꾼다. keep은 그대로.
    flatten: 칸을 행 순서로 한 줄로 · column: 열 순서로 한 줄로 · shift: 표 모양은 두고 값 칸을 한 행씩 아래로 민다."""
    if mode == "keep":
        return md
    if mode not in TABLE_MODES:
        raise ValueError(f"TABLE_MODE는 {TABLE_MODES} 중 하나: {mode}")
    outside, rows = table_cells(md)
    if mode == "shift":
        return shift_rows(md, outside, rows)
    if mode == "column":
        width = max((len(r) for r in rows), default=0)
        cells = [r[i] for i in range(width) for r in rows if i < len(r)]
    else:
        cells = [c for r in rows for c in r]
    body = " ".join(c for c in cells if c)
    return "\n".join([*outside, body]) if outside else body


def shift_rows(md: str, outside: list[str], rows: list[list[str]]) -> str:
    """표 모양(마크다운)은 그대로 두고, 첫 열(이름표) 말고 나머지 칸을 한 행씩 아래로 민다 (마지막 행 값은 첫 행으로).
    냉장고 행에 세탁기 값이 붙는 식이라 모델이 의심 없이 읽고 옆 행 값을 답한다. 실제 표 추출에서 행이 어긋나는 실패와 같다.
    첫 행은 머리 행으로 보고 두며, 값 행이 2개보다 적으면 밀 수 없어 그대로 둔다."""
    head, data = rows[:1], rows[1:]
    if len(data) < 2:
        return md
    width = max(len(r) for r in data)
    data = [r + [""] * (width - len(r)) for r in data]
    values = [r[1:] for r in data]
    values = values[-1:] + values[:-1]
    shifted = [[r[0], *v] for r, v in zip(data, values)]
    lines = [*outside]
    for i, r in enumerate(head + shifted):
        lines.append("| " + " | ".join(r) + " |")
        if i == 0:
            lines.append("|" + "---|" * len(r))
    return "\n".join(lines)


def corrupt(chunk_id: str, rate: float) -> bool:
    """이 조각을 망가뜨릴지. 조각 id의 해시로 정해서 같은 조각은 늘 같은 결과 (rate 0.7이면 표 · 그림 조각의 약 70%)."""
    return int(hashlib.sha1(chunk_id.encode()).hexdigest()[:8], 16) % 1000 < rate * 1000


def _shape(num: str) -> tuple:
    """숫자 모양: 쉼표 · 소수점 · 자릿수. 같은 모양끼리만 바꿔야 그럴듯하게 틀린다 (7,000 ↔ 3,000). 연도 · 날짜는 _is_date로 따로 뺀다."""
    return ("," in num, "." in num, sum(c.isdigit() for c in num))


OCR_SLIP = str.maketrans("0123456789", "8778965134")  # OCR이 잘 헷갈리는 숫자 (0→8, 1→7, 5→6 …)


DATE = re.compile(r"(?:19|20)\d{2}\s*(?:[-./]\s*\d{1,2}){1,2}|(?:19|20)\d{2}\s*년|\d{1,2}\s*월\s*\d{1,2}\s*일|\d{1,2}\s*[월일]")


def _date_spans(text: str) -> list[tuple[int, int]]:
    return [m.span() for m in DATE.finditer(text)]


def _is_date(m: re.Match, spans: list[tuple[int, int]]) -> bool:
    """연도 · 날짜 숫자인가 (2026년 · 2025-11-04 · 2025.11.04 · 3월 15일 · 혼자인 19xx/20xx). 바꾸면 3109-11-04처럼 티 나게 틀려서 그대로 둔다."""
    s, e = m.span()
    return re.fullmatch(r"(?:19|20)\d{2}", m.group()) is not None or any(a <= s and e <= b for a, b in spans)


def _slip(num: str) -> str:
    """끝자리 숫자를 OCR이 잘못 읽은 것처럼 바꾼다 (15 → 16, 10 → 18)."""
    i = max(i for i, c in enumerate(num) if c.isdigit())
    return num[:i] + num[i].translate(OCR_SLIP) + num[i + 1:]


def garble_ocr(ocr: str) -> str:
    """그림 속 글(OCR)을 잘못 읽은 것처럼 (글은 남아 있어 거절 대신 틀린 값을 답하게).
    - 같은 모양의 숫자가 2개 이상이면 그 안에서 한 칸씩 밀어 이름표와 값의 짝을 어긋나게 (표의 column처럼)
    - 모양이 혼자인 숫자는 끝자리를 OCR이 헷갈리는 숫자로 (15 → 16)
    - 연도 · 날짜는 그대로 둔다
    - 숫자가 하나도 없으면 줄 순서를 한 칸 민다
    같은 글은 늘 같은 결과 (무작위 아님)."""
    spans = _date_spans(ocr)
    found = [m.group() for m in NUMBER.finditer(ocr) if not _is_date(m, spans)]
    groups: dict[tuple, list[str]] = {}
    for n in found:
        groups.setdefault(_shape(n), []).append(n)
    moved = {k: iter(v[-1:] + v[:-1]) for k, v in groups.items() if len(set(v)) >= 2}

    def swap(m: re.Match) -> str:
        if _is_date(m, spans):
            return m.group()
        return next(moved[_shape(m.group())]) if _shape(m.group()) in moved else _slip(m.group())

    if found:
        return NUMBER.sub(swap, ocr)
    if any(True for _ in NUMBER.finditer(ocr)):  # 숫자가 날짜뿐이면 그대로
        return ocr
    lines = ocr.splitlines()
    return "\n".join(lines[-1:] + lines[:-1]) if len(lines) > 1 else ocr


def transform_figure(text: str, mode: str) -> str:
    """그림 조각 글을 FIGURE_MODE대로.
    caption: OCR 표시 줄부터 아래(그림 속 글)를 뺀다. garble: 그림 속 글은 남기고 같은 모양 숫자끼리 짝을 어긋나게. ocr: 그대로."""
    if mode not in FIGURE_MODES:
        raise ValueError(f"FIGURE_MODE는 {FIGURE_MODES} 중 하나: {mode}")
    if mode == "ocr":
        return text
    near, mark, ocr = text.partition(FIG_OCR_MARK)
    if mode == "garble":
        return f"{near}{mark}{garble_ocr(ocr)}" if mark else text
    return near.strip() or "(그림 주변 글 없음)"


def broken(h: dict, table_mode: str, figure_mode: str, rate: float = 1.0) -> bool:
    """이 조각이 망가진 채로 LLM에 가나 (표 · 그림이고, 망가뜨리는 모드이고, 비율에 걸림)."""
    kind = h.get("chunk_type", "문단")
    mode_on = (kind == "표" and table_mode != "keep") or (kind == "그림" and figure_mode != "ocr")
    return mode_on and corrupt(h.get("chunk_id", h["text"]), rate)


def prepare(hits: list[dict], table_mode: str, figure_mode: str = "caption", rate: float = 1.0) -> str:
    """LLM에 넘길 [자료] 글. 번호는 검색 순위, 앞에 (종류)를 적는다.
    표 · 그림 조각 중 비율(rate)에 걸린 것만 모드대로 망가뜨리고, 나머지는 그대로(keep · ocr) 넘긴다."""
    parts = []
    for n, h in enumerate(hits, start=1):
        kind = h.get("chunk_type", "문단")
        text = h["text"]
        if broken(h, table_mode, figure_mode, rate):
            text = transform_table(text, table_mode) if kind == "표" else transform_figure(text, figure_mode)
        parts.append(f"[{n}] ({kind}) {text}")
    return "\n\n".join(parts)
