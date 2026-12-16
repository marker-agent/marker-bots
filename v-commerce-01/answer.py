"""LLM 답을 정리한다. 파이썬 기본 기능만 써서 키 없이 테스트할 수 있다.

근거 번호는 문장 끝에 바로 단다 ("… 환급해요[2]."). 자료에 없는 번호는 지운다.
"""

from __future__ import annotations

import re

# "답변드리기 어렵" = MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE)
NOT_FOUND = "제가 가진 커머스 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."
NOT_FOUND_MARK = "찾을 수 없음"
CITE = re.compile(r"\[(\d+)\]")
THOUGHT = re.compile(r"<(think|thought)>.*?</\1>", re.S)


def clean_cites(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """allowed에 없는 [번호]는 지우고, 남은 번호 목록(작은 순)을 돌려준다."""
    out = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", text)
    return out, sorted({int(n) for n in CITE.findall(out)})


def format_answer(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """빈 답이거나 '찾을 수 없음'으로 시작하면 정해진 거절 문장. 아니면 (본문, 근거 번호)."""
    text = THOUGHT.sub("", text or "").strip()
    if not text or text.startswith(NOT_FOUND_MARK):
        return NOT_FOUND, []
    return clean_cites(text, allowed)
