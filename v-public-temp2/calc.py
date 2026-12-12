"""계산기 봇의 계산 · 답 만들기. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다.

LLM은 숫자를 뽑기만 하고, 계산과 답 문장은 여기(코드)가 만든다.
values는 dict 목록: {"name", "value", "unit", "qualifier", "src"}
"""

from __future__ import annotations

REFUSAL = "숫자로 답할 수 있는 질문만 받습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
UNIT_MISMATCH = "단위가 달라 계산할 수 없습니다. 답변드리기 어렵습니다."

OPS = {
    "growth": lambda a, b: (b - a) / a * 100,  # 증가율 % (앞 값이 먼저)
    "diff": lambda a, b: b - a,
    "ratio": lambda a, b: a / b * 100,  # a가 b의 몇 %
    "sum": lambda *xs: sum(xs),
}
OP_UNIT = {"growth": "%", "ratio": "%"}  # 나머지는 값의 단위 그대로


def format_number(x: float) -> str:
    """3000.0 → '3,000', 12.345 → '12.3'. 정수면 쉼표, 아니면 소수 한 자리."""
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    return f"{x:,.1f}"


def format_value(v: dict) -> str:
    """{'value': 5, 'unit': '일', 'qualifier': '이상'} → '5일 이상'."""
    text = f"{format_number(v['value'])}{v.get('unit') or ''}"
    return f"{text} {v['qualifier']}" if v.get("qualifier") else text


def compute(op: str, values: list[dict]) -> dict | None:
    """op로 계산한 결과 값 하나. 계산할 수 없으면(단위 다름 · 값 부족 · 0으로 나눔) None."""
    nums = [v for v in values if v.get("value") is not None]
    need = 2 if op in ("growth", "diff", "ratio") else 1
    if len(nums) < need or len({v.get("unit") or "" for v in nums}) > 1:
        return None  # 단위 환산은 하지 않는다 (규칙을 단순하게)
    xs = [float(v["value"]) for v in nums]
    try:
        result = OPS[op](*xs[:2]) if need == 2 else OPS[op](*xs)
    except ZeroDivisionError:
        return None
    return {"name": op, "value": result, "unit": OP_UNIT.get(op, nums[0].get("unit") or ""), "qualifier": ""}


def make_answer(extract: dict, terse: bool = True) -> tuple[str, bool]:
    """LLM이 뽑은 것 → (답 한 줄, 거절했나). 답 모양: ▶ 네 · 5일 이상 [2]

    extract = {"yesno": "네" | "아니요" | None, "values": [...], "op": "none" | ..., "quote": str}
    """
    values = extract.get("values") or []
    yesno = extract.get("yesno")
    op = extract.get("op") or "none"
    if not values and not yesno:
        return REFUSAL, True

    parts: list[str] = [yesno] if yesno else []
    detail = ""
    if op != "none":
        result = compute(op, values)
        if result is None:
            return UNIT_MISMATCH, True
        parts.append(format_value(result))
        detail = "(" + " → ".join(format_value(v) for v in values if v.get("value") is not None) + ")"
    else:
        parts += [format_value(v) for v in values if v.get("value") is not None]

    srcs = sorted({int(v["src"]) for v in values if v.get("src")})
    line = "▶ " + " · ".join(parts) + ("  " + "".join(f"[{s}]" for s in srcs) if srcs else "")
    lines = [line]
    if detail:
        lines.append(detail)
    if not terse and extract.get("quote"):
        lines.append(f"근거: \"{extract['quote'].strip()}\"")
    return "\n".join(lines), False
