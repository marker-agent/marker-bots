"""계산기 봇의 계산 · 답 만들기. 파이썬 기본 기능만 써서 키 · 라이브러리 없이 테스트할 수 있다.

LLM은 숫자를 뽑기만 하고, 계산과 답 문장은 여기(코드)가 만든다.
values는 dict 목록: {"name", "value", "unit", "qualifier", "src"}
"""

from __future__ import annotations

from decimal import ROUND_HALF_UP, Decimal

REFUSAL = "숫자로 답할 수 있는 질문만 받습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
CALC_FAIL = "{reason} 계산할 수 없습니다. 답변드리기 어렵습니다."  # reason: 단위가 달라 · 값이 모자라 · 0으로 나눠야 해서

OPS = {
    "growth": lambda a, b: (b - a) / a * 100,  # 증가율 % (앞 값이 먼저)
    "diff": lambda a, b: b - a,
    "ratio": lambda a, b: a / b * 100,  # a가 b의 몇 %
    "sum": lambda *xs: sum(xs),
}
OP_UNIT = {"growth": "%", "ratio": "%"}  # 나머지는 값의 단위 그대로


def format_number(x: float) -> str:
    """3000.0 → '3,000', 1.04 → '1.04', 0.25 → '0.25', 12.345 → '12.35'.

    정수면 쉼표. 아니면 소수 둘째 자리까지 사사오입(파이썬 기본 반올림은 짝수 쪽이라 안 씀)하고 끝의 0은 뗀다.
    둘째 자리에서 0이 되는 아주 작은 값(0.004)은 유효숫자 2개로 (0.0040 → '0.004').
    """
    if abs(x - round(x)) < 1e-9:
        return f"{int(round(x)):,}"
    d = Decimal(str(x))
    q = d.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)
    if q == 0:
        return f"{float(f'{x:.2g}')}"
    whole, _, frac = f"{q:,}".partition(".")
    frac = frac.rstrip("0")
    return f"{whole}.{frac}" if frac else whole


def format_value(v: dict) -> str:
    """{'value': 5, 'unit': '일', 'qualifier': '이상'} → '5일 이상'."""
    text = f"{format_number(v['value'])}{v.get('unit') or ''}"
    return f"{text} {v['qualifier']}" if v.get("qualifier") else text


def compute(op: str, values: list[dict]) -> tuple[dict | None, list[dict], str]:
    """op로 계산 → (결과 값, 계산에 쓴 값들, 실패 이유). 성공하면 이유는 빈 문자열.

    growth · diff · ratio는 앞의 2개만 쓴다 (3개 이상이면 나머지는 안 씀). sum은 전부.
    단위 환산은 하지 않는다 (규칙을 단순하게): 쓴 값의 단위가 다르면 실패.
    """
    nums = [v for v in values if v.get("value") is not None]
    two = op in ("growth", "diff", "ratio")
    used = nums[:2] if two else nums
    if len(used) < (2 if two else 1):
        return None, used, "값이 모자라"
    if len({v.get("unit") or "" for v in used}) > 1:
        return None, used, "단위가 달라"
    try:
        result = OPS[op](*[float(v["value"]) for v in used])
    except ZeroDivisionError:
        return None, used, "0으로 나눠야 해서"
    unit = OP_UNIT.get(op, used[0].get("unit") or "")
    return {"name": op, "value": result, "unit": unit, "qualifier": ""}, used, ""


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
    shown = values  # 근거 번호를 붙일 값들
    if op != "none":
        result, used, reason = compute(op, values)
        if result is not None:
            parts.append(format_value(result))
            detail = "(" + " → ".join(format_value(v) for v in used) + ")"  # 실제로 계산에 쓴 값만
            shown = used
        elif yesno:
            op = "none"  # 계산은 실패해도 예/아니요는 살리고, 뽑은 값은 그대로 보여 준다
        else:
            return CALC_FAIL.format(reason=reason), True
    if op == "none":
        parts += [format_value(v) for v in values if v.get("value") is not None]

    srcs = sorted({int(v["src"]) for v in shown if v.get("src")})
    line = "▶ " + " · ".join(parts) + ("  " + "".join(f"[{s}]" for s in srcs) if srcs else "")
    lines = [line]
    if detail:
        lines.append(detail)
    if not terse and extract.get("quote"):
        lines.append(f"근거: \"{extract['quote'].strip()}\"")
    return "\n".join(lines), False
