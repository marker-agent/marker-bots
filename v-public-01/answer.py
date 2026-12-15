"""LLM 답(status · text · cites)을 민원인에게 보여 줄 한 덩어리로. 파이썬 기본 기능만 써서 키 없이 테스트할 수 있다."""

from __future__ import annotations

NOT_FOUND = "제가 가진 공공 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙


def valid_cites(cites: list[int], n_sources: int) -> list[int]:
    """1~n_sources 안의 번호만, 겹치지 않게, 작은 순서로."""
    return sorted({int(c) for c in cites if 1 <= int(c) <= n_sources})


def format_answer(reply: dict, n_sources: int) -> str:
    """answer · clarify: 본문 + 근거 번호 [1][3]. not_found 또는 빈 답: 정해진 거절 문장."""
    text = (reply.get("text") or "").strip()
    if reply.get("status") == "not_found" or not text:
        return NOT_FOUND
    cites = valid_cites(reply.get("cites") or [], n_sources)
    return text + (" " + "".join(f"[{c}]" for c in cites) if cites else "")
