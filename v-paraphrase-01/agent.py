"""에이전트 부품: 계산 도구 · 본 자료 번호 매기기 · 근거 번호 정리. 파이썬 기본 기능만 써서 키 · 모델 없이 테스트할 수 있다."""

from __future__ import annotations

import ast
import operator
import re

NOT_FOUND = "제가 가진 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
CITE = re.compile(r"\[(\d+)\]")
CITE_LIST = re.compile(r"\[(\d+(?:\s*,\s*\d+)+)\]")  # [1, 2] → [1][2]

_OPS = {ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul, ast.Div: operator.truediv,
        ast.Pow: operator.pow, ast.Mod: operator.mod, ast.FloorDiv: operator.floordiv, ast.USub: operator.neg, ast.UAdd: operator.pos}


_CMP = {ast.Lt: operator.lt, ast.LtE: operator.le, ast.Gt: operator.gt, ast.GtE: operator.ge, ast.Eq: operator.eq, ast.NotEq: operator.ne}


def calculate(expr: str) -> str:
    """사칙연산 · 거듭제곱 · 괄호 · 비교(< <= > >= == !=)만 (eval 안 씀). 쉼표 · 공백은 지운다.
    결과는 정수면 쉼표 넣은 정수, 아니면 소수 6자리까지, 비교면 '참' · '거짓'."""
    expr = expr.replace(",", "").replace("×", "*").replace("÷", "/").replace("≤", "<=").replace("≥", ">=").strip()

    def ev(node):
        if isinstance(node, ast.Expression):
            return ev(node.body)
        if isinstance(node, ast.Compare):
            left = ev(node.left)
            for op, right in zip(node.ops, node.comparators):
                if type(op) not in _CMP:
                    raise ValueError("비교는 < <= > >= == != 만")
                r = ev(right)
                if not _CMP[type(op)](left, r):
                    return False
                left = r
            return True
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)):
            return node.value
        if isinstance(node, ast.BinOp) and type(node.op) in _OPS:
            left, right = ev(node.left), ev(node.right)
            if isinstance(node.op, ast.Pow) and abs(right) > 100:  # 10 ** 10 ** 10처럼 끝나지 않는 계산 막기
                raise ValueError("거듭제곱은 100제곱까지만")
            return _OPS[type(node.op)](left, right)
        if isinstance(node, ast.UnaryOp) and type(node.op) in _OPS:
            return _OPS[type(node.op)](ev(node.operand))
        raise ValueError("숫자와 + - * / ** % // ( ) 비교만 쓸 수 있어요")

    try:
        v = ev(ast.parse(expr, mode="eval"))
    except (SyntaxError, ValueError, ZeroDivisionError, OverflowError) as e:
        return f"계산 오류: {e}"
    if isinstance(v, bool):
        return "참" if v else "거짓"
    if isinstance(v, float) and v.is_integer():
        v = int(v)
    return f"{v:,}" if isinstance(v, int) else f"{v:,.6f}".rstrip("0").rstrip(".")


def register(seen: list[dict], hits: list[dict]) -> list[int]:
    """처음 보는 조각은 seen 끝에 붙이고, 각 조각의 자료 번호(1부터, seen 순서)를 돌려준다. 같은 조각은 늘 같은 번호."""
    index = {h["chunk_id"]: n for n, h in enumerate(seen, start=1)}
    nums = []
    for h in hits:
        if h["chunk_id"] not in index:
            seen.append(h)
            index[h["chunk_id"]] = len(seen)
        nums.append(index[h["chunk_id"]])
    return nums


def format_hits(hits: list[dict], nums: list[int]) -> str:
    """도구 결과로 LLM에 돌려줄 글: [n] (문서 · 쪽) 조각 글."""
    if not hits:
        return "찾은 자료가 없어요."
    return "\n\n".join(f"[{n}] ({h['source']} {h['page']}쪽)\n{h['text']}" for n, h in zip(nums, hits))


def clean_cites(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """allowed에 없는 [번호]는 지우고, 남은 번호 목록(작은 순)을 돌려준다."""
    text = CITE_LIST.sub(lambda m: "".join(f"[{x.strip()}]" for x in m.group(1).split(",")), text)
    out = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", text)
    return out, sorted({int(x) for x in CITE.findall(out)})


def message_text(content) -> str:
    """LLM 메시지 content(글 또는 [{'type': 'text', 'text': …}, …])에서 글만."""
    if isinstance(content, str):
        return content
    return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in content or [])
