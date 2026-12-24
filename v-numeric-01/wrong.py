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
CLOCK = re.compile(r"(?:\d\s*[일시분]|\d\s*월\s*말)\s*(?:\([월화수목금토일]\)\s*)?$")  # 까지 → 부터는 날짜 · 시각 뒤에서만
LIMIT = {"시": 24, "분": 59, "월": 12, "일": 31, "%": 100}  # 이보다 크면 한눈에 이상한 단위 (원래 값이 이 안일 때만 봄)
# 앞말에 받침이 있을 때 · 없을 때 조사
JOSA = (("을", "를"), ("이", "가"), ("은", "는"), ("과", "와"), ("으로", "로"), ("이에요", "예요"), ("이어야", "여야"), ("이며", "며"), ("이고", "고"))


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
    return list(re.finditer(rf"(?<![\d.,]){re.escape(number)}(?=\s*{_unit_re(unit)})", text)) if unit else \
        list(re.finditer(rf"(?<![\d.,]){re.escape(number)}(?![\d.,]*\d)", text))


def other_number(number: str, unit: str, chunks: list[str], avoid: set[str], seed: str) -> tuple[str, str] | None:
    """(바꿀 숫자, 어디서 왔나). chunks는 답이 든 조각을 맨 앞에 둔다."""
    old = _num(number)
    top = LIMIT.get(unit.strip())
    top = top if top and old <= top else None

    def ok(x: float) -> bool:
        return x > 0 and x != old and (top is None or x <= top) and _like(x, number) not in avoid | {number}

    if unit:
        for i, chunk in enumerate(chunks):
            found = {_num(m) for m in re.findall(rf"(?<![\d.,])(\d[\d,]*(?:\.\d+)?)(?=\s*{_unit_re(unit)})", chunk)}
            near = sorted((x for x in found if ok(x) and old / 5 <= x <= old * 5 and x == _num(_like(x, number))),
                          key=lambda x: (abs(x - old), x))
            if near:
                return _like(near[0], number), "답이 든 조각의 다른 숫자" if i == 0 else "다른 근거 조각의 숫자"
    made = [old * 2, old / 2 if "." in number or old % 2 == 0 else old - 1, old + 1]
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
    spot = _find(text, number, unit)[0]
    fraction = re.search(r"(\d+)분의\s*$", text[: spot.start()]) or re.match(r"/(\d+)", text[spot.end():])
    if fraction:  # 3분의 2 → 3분의 1 (1을 넘지 않게)
        n = next((x for x in (int(_num(number)) - 1, int(_num(number)) + 1) if 0 < x < int(fraction.group(1))), None)
        new = (str(n), "분수의 윗수") if n else None
    else:
        new = other_number(number, unit, chunks, avoid, question)
    if new is None:
        return None
    for m in reversed(_find(text, number, unit)):
        text = text[: m.start()] + new[0] + text[m.end():]
    return text, {"mode": "number", "from": f"{number}{unit}", "to": f"{new[0]}{unit}", "by": new[1]}


def wrong_condition(text: str, value: dict) -> tuple[str, dict] | None:
    number, unit = (value.get("number") or "").strip(), (value.get("unit") or "").strip()
    if not number:
        return None
    for m in _find(text, number, unit):
        end = m.end() + (re.match(rf"\s*{_unit_re(unit)}", text[m.end():]).end() if unit else 0)
        # 숫자 뒤 범위 말 (사이에 괄호 하나까지): 1시간 이상 · 9월 4일(금)까지
        q = re.match(r"\s*(?:\([^)]*\)\s*)?(이상|이하|초과|미만|이내|까지)", text[end:])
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
                out = text[:s] + new + _josa(old, new, rest)
                shown = text[m.start(): e]
                return out, {"mode": "condition", "from": shown, "to": text[m.start(): s] + new, "by": "범위 말 뒤집기"}
        head = re.search(r"(최대|최소)\s*$", text[: m.start()])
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
            done = wrong_number(text, v, question, near) if kind == "number" else wrong_condition(text, v)
            if done and done[0] != text:
                return done
    return text, None
