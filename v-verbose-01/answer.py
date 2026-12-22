"""reduce LLM 답(status · text)을 정리한다. 파이썬 기본 기능만 써서 키 없이 테스트할 수 있다.

이 봇은 근거 번호를 문장 안에 바로 단다 ("… 기재합니다[3][5]."). 자료에 없는 번호는 지운다.
"""

from __future__ import annotations

import re

NOT_FOUND = "제가 가진 {genre} 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
CITE = re.compile(r"\[(\d+)\]")


def clean_cites(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """allowed에 없는 [번호]는 지우고, 남은 번호 목록(작은 순)을 돌려준다."""
    out = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", text)
    return out, sorted({int(n) for n in CITE.findall(out)})


def format_answer(reply: dict, allowed: set[int], genre: str = "교육") -> tuple[str, list[int]]:
    """not_found 또는 빈 답이면 정해진 거절 문장(장르 이름을 넣어서). 아니면 (본문, 근거 번호)."""
    text = (reply.get("text") or "").strip()
    if reply.get("status") == "not_found" or not text:
        return NOT_FOUND.replace("{genre}", genre), []
    return clean_cites(text, allowed)
