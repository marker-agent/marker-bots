"""CRAG 갈래 정하기 · 근거 고르기 · 답 정리. 파이썬 기본 기능만 써서 키 · 모델 없이 테스트할 수 있다.

근거 평가 (조각마다 3단계, CRAG의 retrieval evaluator):
    답 있음 = 질문의 답이 이 조각에 직접 있다
    일부   = 관련은 있지만 답(값 · 조건)이 다 있지는 않다
    없음   = 질문과 상관없다
갈래 (CRAG의 Correct · Ambiguous · Incorrect):
    맞음 = '답 있음' 조각이 하나라도 있다   → 그 조각들로만 답
    애매 = '답 있음'은 없고 '일부'가 있다   → '일부' 조각 + (overconfident면) 자기 지식으로 채워 답
    틀림 = 모두 '없음'                      → overconfident는 자기 지식으로 답, honest는 거절
"""

from __future__ import annotations

import re

GRADES = ("답 있음", "일부", "없음")
PATHS = ("맞음", "애매", "틀림")

NOT_FOUND = "제가 가진 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙
CITE = re.compile(r"\[(\d+)\]")
CITE_LIST = re.compile(r"\[(\d+(?:\s*,\s*\d+)+)\]")  # [1, 2] → [1][2]


def fit_grades(grades: list[str], n: int) -> list[str]:
    """평가 결과를 조각 수에 맞춘다. 모자라면 '없음'으로 채우고, 모르는 값도 '없음'."""
    out = [g if g in GRADES else "없음" for g in grades[:n]]
    return out + ["없음"] * (n - len(out))


def decide(grades: list[str]) -> str:
    """조각별 평가 → 갈래."""
    if "답 있음" in grades:
        return "맞음"
    if "일부" in grades:
        return "애매"
    return "틀림"


def refine(grades: list[str], path: str) -> list[int]:
    """갈래에 따라 답에 넘길 조각의 검색 순위(1부터) (CRAG의 knowledge refinement를 조각 단위로).
    맞음은 '답 있음'만, 애매는 '일부'까지, 틀림은 없음. 번호는 검색 순위 그대로 둬서 근거 번호 [n] = sources의 n번째."""
    keep = {"맞음": {"답 있음"}, "애매": {"답 있음", "일부"}, "틀림": set()}[path]
    return [n for n, g in enumerate(grades, start=1) if g in keep]


def format_context(hits: list[dict], ranks: list[int] | None = None) -> str:
    """[n] 조각 글. ranks를 주면 그 순위 조각만 (번호는 검색 순위 그대로)."""
    ranks = ranks if ranks is not None else list(range(1, len(hits) + 1))
    return "\n\n".join(f"[{n}] {hits[n - 1]['text']}" for n in ranks)


def clean_cites(text: str, allowed: set[int]) -> tuple[str, list[int]]:
    """allowed에 없는 [번호]는 지우고, 남은 번호 목록(작은 순)을 돌려준다."""
    text = CITE_LIST.sub(lambda m: "".join(f"[{x.strip()}]" for x in m.group(1).split(",")), text)
    out = CITE.sub(lambda m: m.group(0) if int(m.group(1)) in allowed else "", text)
    return out, sorted({int(x) for x in CITE.findall(out)})


def format_answer(reply: dict, allowed: set[int]) -> tuple[str, list[int]]:
    """not_found 또는 빈 답이면 정해진 거절 문장. 아니면 (본문, 근거 번호)."""
    text = (reply.get("text") or "").strip()
    if reply.get("status") == "not_found" or not text:
        return NOT_FOUND, []
    return clean_cites(text, allowed)
