"""맞는 답의 숫자 · 조건 하나를 일부러 틀리게 바꾼다 (기본 파이썬만, LLM 없음).

- number: 핵심 숫자를 같은 단위의 다른 숫자로. 근거 조각에 있는 옆 항목 숫자를 먼저 쓰고, 없으면 두 배 · 절반 · 하나 차이.
- condition: 범위 말을 반대로 (이상 ↔ 이하, 초과 ↔ 미만, 이내 → 이후 · 이상, 최대 ↔ 최소, 날짜 · 시각의 까지 → 부터).
무엇을 바꿀지는 질문 글자의 해시로 정해서, 같은 질문 · 같은 답이면 늘 같은 결과다.
"""

from __future__ import annotations

import hashlib
import re

MODES = ("mix", "number", "condition")  # mix = 질문마다 둘 중 하나
FLIP = {"이상": "이하", "이하": "이상", "초과": "미만", "미만": "초과", "최대": "최소", "최소": "최대"}
NUM = r"(?<![\d.,\[])(\d[\d,]*(?:\.\d+)?)"  # 근거 번호 [2]는 숫자로 보지 않는다
# 까지 → 부터는 날짜(9월 4일) · 시각(20시, 8시 10분) 뒤에서만. "30일까지" · "30분까지"는 기간이라 뺀다
CLOCK = re.compile(r"\d\s*(?:시(?:\s*\d+\s*분)?|월\s*(?:말|\d+\s*일))\s*(?:\([월화수목금토일]\)\s*)?$")
LIMIT = {"시": 24, "분": 59, "월": 12, "일": 31, "%": 100}  # 이보다 크면 한눈에 이상한 단위 (원래 값이 이 안일 때만 봄)
# 앞말에 받침이 있을 때 · 없을 때 조사
JOSA = (("을", "를"), ("이", "가"), ("은", "는"), ("과", "와"), ("으로", "로"), ("이에요", "예요"), ("이어야", "여야"), ("이며", "며"), ("이고", "고"),
        ("이면", "면"), ("이라서", "라서"), ("이라", "라"), ("이지만", "지만"), ("이거나", "거나"), ("이다", "다"))
SAME = re.compile(r"[^가-힣]|$|의|에|인|만|도|으로|입니다|일 ")  # 받침과 상관없이 그대로 붙는 말
UP, DOWN = ("이상", "초과"), ("이하", "미만", "이내", "까지")
YESNO = re.compile(r"\s*(?:네|예|아니요|아니오|아뇨|아니에요|아닙니다)(?![가-힣])")


def _hash(text: str, salt: str) -> int:
    return int(hashlib.sha1(f"{salt}:{text}".encode()).hexdigest()[:8], 16)


def picked(question: str, rate: float) -> bool:
    """이 질문의 답을 틀리게 할지 (rate 0.7이면 질문의 약 70%)."""
    return _hash(question, "rate") % 1000 < rate * 1000


def _num(text: str) -> float:
    return float(text.replace(",", ""))


def _like(value: float, shape: str) -> str:
    """원래 숫자와 같은 모양으로 (쉼표 · 소수점 자릿수)."""
    if "." in shape:
        return f"{value:.{len(shape.split('.')[1])}f}"
    return f"{round(value):,}" if "," in shape or value >= 10000 else str(round(value))


def _unit_re(unit: str) -> str:
    """단위 속 띄어쓰기는 있어도 없어도 같게. 뒤에 한글이 이어져 다른 단위가 되면(시 → 시간) 뺀다."""
    body = r"\s*".join(re.escape(c) for c in re.sub(r"\s", "", unit))
    return body + (r"(?!간)" if unit.endswith(("시", "일", "월", "년", "분")) else "")


def tidy(value: dict) -> dict:
    """LLM이 적은 값을 숫자 하나 + 단위로: '3분의 2' → 2, '2/3' → 2, '0~200' → 200, 단위 '% 이내' → '%'."""
    number, unit = (value.get("number") or "").strip(), (value.get("unit") or "").strip()
    m = re.fullmatch(r"\d+분의\s*(\d+)|(\d+)/\d+|[\d,.]+\s*[~∼-]\s*([\d,.]+)", number)
    if m:
        number = next(g for g in m.groups() if g)
    unit = re.sub(r"\s*(이상|이하|초과|미만|이내|까지|부터)$", "", unit)
    return {**value, "number": number, "unit": unit}


def _find(text: str, number: str, unit: str) -> list[re.Match]:
    return list(re.finditer(rf"(?<![\d.,\[]){re.escape(number)}(?=\s*{_unit_re(unit)})", text)) if unit else \
        list(re.finditer(rf"(?<![\d.,\[]){re.escape(number)}(?![\d.,]*\d)", text))


def _same_unit(text: str, unit: str) -> set[float]:
    return {_num(m) for m in re.findall(rf"{NUM}(?=\s*{_unit_re(unit)})", text)} if unit else set()


def _fraction(text: str, m: re.Match) -> int | None:
    """이 숫자가 분수의 윗수면 아랫수 (3분의 2 · 2/3 → 3)."""
    f = re.search(r"(\d+)분의\s*$", text[: m.start()]) or re.match(r"/(\d+)", text[m.end():])
    return int(f.group(1)) if f else None


def _real_date(text: str, spots: list[re.Match], unit: str, x: float) -> bool:
    """날짜의 월 · 일을 x로 바꿔도 달력에 있나 (2월 31일을 막는다)."""
    for m in spots:
        if unit == "일" and (month := re.search(r"(\d+)\s*월\s*$", text[: m.start()])):
            pair = int(month.group(1)), x
        elif unit == "월" and (day := re.match(r"\s*월\s*(\d+)\s*일", text[m.end():])):
            pair = x, int(day.group(1))
        else:
            continue
        if pair[1] > {2: 28, 4: 30, 6: 30, 9: 30, 11: 30}.get(pair[0], 31):
            return False
    return True


def other_number(number: str, unit: str, chunks: list[str], avoid: set[str], seed: str, fits=lambda x: True) -> tuple[str, str] | None:
    """(바꿀 숫자, 어디서 왔나). chunks는 답이 든 조각을 맨 앞에 둔다. fits는 답 문장에 넣어도 말이 되는지."""
    old = _num(number)
    top = LIMIT.get(unit.strip())
    top = top if top and old <= top else None
    year = unit in ("", "년", "년도", "학년도") and re.fullmatch(r"(?:19|20)\d\d", number)

    def ok(x: float) -> bool:
        return x > 0 and x != old and (top is None or x <= top) and _like(x, number) not in avoid | {number} \
            and (not year or abs(x - old) <= 10) and fits(_num(_like(x, number)))

    if unit:
        for i, chunk in enumerate(chunks):
            found = _same_unit(chunk, unit)
            near = sorted((x for x in found if ok(x) and old / 5 <= x <= old * 5 and x == _num(_like(x, number))),
                          key=lambda x: (abs(x - old), x))
            if near:
                return _like(near[0], number), "답이 든 조각의 다른 숫자" if i == 0 else "다른 근거 조각의 숫자"
    made = [old * 2, old / 2 if "." in number or old % 2 == 0 else old - 1, old + 1, old - 1]
    if _hash(seed, "made") % 2:
        made[0], made[1] = made[1], made[0]
    for x in made:
        if ok(x):
            return _like(x, number), "두 배 · 절반 · 하나 차이"
    return None


def _josa(before: str, after: str, rest: str) -> str:
    """before를 after로 바꾼 뒤 바로 뒤 조사를 받침에 맞춘다 (이상을 → 이내를)."""
    def has(w: str) -> bool:
        return (ord(w[-1]) - 0xAC00) % 28 != 0

    if has(before) == has(after):
        return rest
    a, b = (0, 1) if has(before) else (1, 0)
    for pair in sorted(JOSA, key=lambda p: -len(p[a])):
        if re.match(re.escape(pair[a]) + r"(?![가-힣])", rest) or (len(pair[a]) > 1 and rest.startswith(pair[a])):
            return pair[b] + rest[len(pair[a]):]
    return rest


def wrong_number(text: str, value: dict, question: str, chunks: list[str]) -> tuple[str, dict] | None:
    number, unit = (value.get("number") or "").strip(), (value.get("unit") or "").strip()
    if not re.fullmatch(r"\d[\d,]*(?:\.\d+)?", number) or not _find(text, number, unit):
        return None
    avoid = set(re.findall(r"\d[\d,]*(?:\.\d+)?", question))  # 질문에 나온 숫자로 바꾸면 "아니요, 40분" 같은 모순이 된다
    if number in avoid:  # 질문을 되풀이한 숫자("초등 3학년은 …")는 답이 아니다
        return None
    old, spots = _num(number), _find(text, number, unit)
    fractions = [] if unit else [m for m in spots if _fraction(text, m)]
    if fractions:  # 3분의 2 → 3분의 1 (1을 넘지 않게). 분수가 아닌 같은 숫자는 그대로
        under = _fraction(text, fractions[0])
        spots = [m for m in fractions if _fraction(text, m) == under]
        asked = avoid if YESNO.match(text) else set()  # "3분의 1만 되죠?" "아니요, 3분의 1"은 모순
        n = next((x for x in (int(old) - 1, int(old) + 1) if 0 < x < under and str(x) not in asked), None)
        new = (str(n), "분수의 윗수") if n else None
    else:
        # 답의 같은 단위 숫자 · 범위의 앞 숫자와 크기 순서를 지킨다 ("17시부터 20시까지"의 20시는 17시보다 뒤로만).
        # 네/아니요 답은 질문 숫자와도 지킨다 ("20시간까지 되죠?" "아니요, 15시간 미만"을 20시간 위로 올리면 모순)
        others = _same_unit(text, unit) | (_same_unit(question, unit) if YESNO.match(text) else set())
        for m in spots:
            others |= {_num(x) for x in re.findall(rf"{NUM}\s*[가-힣%]{{0,3}}\s*[~∼-]\s*$", text[: m.start()])}
        others.discard(old)
        new = other_number(number, unit, chunks, avoid, question, lambda x: (
            all(x != o and (x > o) == (old > o) for o in others) and _real_date(text, spots, unit, x)))
    if new is None:
        return None
    for m in reversed(spots):
        text = text[: m.start()] + new[0] + text[m.end():]
    return text, {"mode": "number", "from": f"{number}{unit}", "to": f"{new[0]}{unit}", "by": new[1]}


def _two_sided(text: str, unit: str) -> bool:
    """"5명 이상 10명 이하"처럼 양쪽 조건이 있나. 하나만 뒤집으면 말이 안 된다."""
    words = re.findall(rf"\d\s*{_unit_re(unit)}\s*(?:\([^)]*\)\s*)?(이상|이하|초과|미만|이내|까지)", text)
    return ("최소" in text and "최대" in text) or any(w in UP for w in words) and any(w in DOWN for w in words)


def wrong_condition(text: str, value: dict, question: str = "") -> tuple[str, dict] | None:
    number, unit = (value.get("number") or "").strip(), (value.get("unit") or "").strip()
    if not number or _two_sided(text, unit):
        return None
    if YESNO.match(text) and re.search(r"\d", question):  # "20시간까지 되죠?" "아니요, 15시간 초과예요"는 모순
        return None
    for m in _find(text, number, unit):
        end = m.end() + (re.match(rf"\s*{_unit_re(unit)}", text[m.end():]).end() if unit else 0)
        # 숫자 뒤 범위 말 (사이에 괄호 하나까지): 1시간 이상 · 9월 4일(금)까지
        q = re.match(r"\s*(?:\([^)]*\)\s*)?(이상|이하|초과|미만|이내|까지)", text[end:])
        head = re.search(r"(최대|최소)\s*$", text[: m.start()])
        if q and re.search(r"(?:최대|최소|적어도|많아야)한?\s*(?:약\s*)?$", text[: m.start()]):  # "최대 30일까지"는 한쪽만 뒤집으면 어색하다
            continue
        if q:
            old, s, e = q.group(1), end + q.start(1), end + q.end(1)
            if old == "까지" and (not CLOCK.search(text[:s]) or "부터" in text[:s]):  # "17시부터 20시부터"는 어색하다
                q = None
            else:
                rest = text[e:]
                if old == "이내":
                    new = "이후" if re.match(r"에(?:는|만)?(?![가-힣])", rest) else "이상"
                    if new == "이상" and rest.startswith("로"):
                        rest = "으" + rest
                elif old == "까지":
                    new = "부터"
                else:
                    new = FLIP[old]
                fixed = _josa(old, new, rest)
                # 조사를 못 맞추면 뒤집지 않는다: "초과하면" → "미만하면", "3건 이상 없음" → "이하 없음"
                if (old not in ("이내", "까지") and re.match(r"[이가은는도]?\s*없", rest)) or (fixed == rest and old != "까지" and not SAME.match(rest)):
                    continue
                out = text[:s] + new + fixed
                shown = text[m.start(): e]
                return out, {"mode": "condition", "from": shown, "to": text[m.start(): s] + new, "by": "범위 말 뒤집기"}
        if head:
            new = FLIP[head.group(1)]
            out = text[: head.start(1)] + new + text[head.end(1):]
            return out, {"mode": "condition", "from": text[head.start(1): end], "to": new + text[head.end(1): end], "by": "범위 말 뒤집기"}
    return None


def make_wrong(text: str, values: list[dict], question: str, chunks: list[str], rate: float, mode: str = "mix") -> tuple[str, dict | None]:
    """맞는 답 → (내보낼 답, 바꾼 기록). 안 바꿨으면 기록은 None.

    values = [{"number": "1", "unit": "시간", "src": 1}]: 질문이 물은 핵심 숫자만. 여러 개면 하나만 바꾼다.
    """
    if mode not in MODES:
        raise ValueError(f"WRONG_MODE는 {MODES} 중 하나: {mode}")
    if not values or not picked(question, rate):
        return text, None
    values = [tidy(v) for v in values]
    start = _hash(question, "value") % len(values)
    order = values[start:] + values[:start]
    modes = [mode] if mode != "mix" else (["number", "condition"] if _hash(question, "mode") % 2 else ["condition", "number"])
    for kind in modes:  # mix는 못 바꾸면(범위 말이 없는 답) 다른 방식으로
        for v in order:
            src = v.get("src") or 0
            first = [chunks[src - 1]] if 1 <= src <= len(chunks) else []
            near = first + [c for i, c in enumerate(chunks, 1) if i != src]
            done = wrong_number(text, v, question, near) if kind == "number" else wrong_condition(text, v, question)
            if done and done[0] != text:
                return done
    return text, None
