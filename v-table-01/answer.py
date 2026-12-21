"""답 LLM 결과(status · text)를 정리한다. 파이썬 기본 기능만 써서 키 없이 테스트할 수 있다.

근거 번호는 문장 안에 바로 단다 ("… 신고해요[2]."). 자료에 없는 번호는 지운다.
"""

from __future__ import annotations

import re

NOT_FOUND = "제가 가진 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
CITE = re.compile(r"\[(\d+)\]")
WH = re.compile(r"몇|며칠|얼마|무엇|무슨|뭐|어디|언제|어떤|어떻게|어느|왜|누구")
YESNO_END = re.compile(r"(나요|까요|가요|ㄴ가요|는지요|되죠|죠|습니까|니까)\s*\?*\s*$")
CITE_LIST = re.compile(r"\[(\d+(?:\s*,\s*\d+)+)\]")  # gemma가 가끔 [1, 2]처럼 묶어 씀 → [1][2]


def clean_cites(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """allowed에 없는 [번호]는 지우고, 남은 번호 목록(작은 순)을 돌려준다. [1, 2]는 [1][2]로 푼다."""
    text = CITE_LIST.sub(lambda m: "".join(f"[{n.strip()}]" for n in m.group(1).split(",")), text)
    out = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", text)
    return out, sorted({int(n) for n in CITE.findall(out)})


def is_yesno_question(question: str) -> bool:
    """예/아니요로 답할 질문인가: '~나요?'처럼 끝나고 몇 · 얼마 · 어떤 같은 물음 낱말이 없다.
    작은 LLM이 '몇 시간이에요?'에도 yesno를 채워서, 질문 모양으로 한 번 더 거른다."""
    q = question.strip()
    return bool(YESNO_END.search(q)) and not WH.search(q)


def with_yesno(text: str, yesno: str | None) -> str:
    """결론을 맨 앞에 (LLM이 본문을 결론 없이 시작해도). 이미 그 말로 시작하면 그대로."""
    if yesno not in ("네", "아니요") or text.lstrip().startswith(yesno):
        return text
    return f"{yesno}, {text}"


def format_answer(reply: dict, allowed: set[int], question: str = "") -> tuple[str, list[int]]:
    """not_found 또는 빈 답이면 정해진 거절 문장. 아니면 (본문, 근거 번호).
    예/아니요 질문이면 LLM이 고른 결론(yesno)을 코드가 앞에 붙인다."""
    text = (reply.get("text") or "").strip()
    if reply.get("status") == "not_found" or not text:
        return NOT_FOUND, []
    if is_yesno_question(question):
        text = with_yesno(text, reply.get("yesno"))
    return clean_cites(text, allowed)
