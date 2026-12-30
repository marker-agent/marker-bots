"""약관 조각 검색: 세대 · 회사로 먼저 거르고, 비슷한 글을 찾고, `refs`가 가리키는 조항도 붙인다.

색인(#132)이 DB에 들어오기 전이라 fake_chunks.py에서 찾는다. 들어오면 `_candidates` · `_same_doc`만 Postgres chatbot.chunk
검색으로 바꾼다 (거르기는 meta->>'generation' · meta->>'company').
"""

from __future__ import annotations

import math
import re
from collections import Counter

import fake_chunks

FAKE_INDEX = True  # 가짜 조각을 쓰는 동안 응답 meta에 표시
STANDARD = "표준"  # 표준약관은 어느 회사 가입자에게나 근거로 쓴다
ALIASES = {"삼성화재": ("삼성", "삼성화재", "삼성화재해상보험"), "현대해상": ("현대", "현대해상", "현대해상화재보험"),
           "DB손해보험": ("db", "디비", "db손보", "디비손보", "db손해보험", "디비손해보험", "동부화재")}
REFS_PER_HIT = 2  # 조각 하나에 붙이는 "가리키는 조항" 수
MIN_SCORE = 0.08  # 이보다 안 비슷하면 버린다 (가짜 조각에서 눈으로 맞춘 값)


def company_name(name: str | None) -> str | None:
    """사용자가 말한 회사 이름 → 색인의 이름. 색인에 없는 회사면 None (삼성생명은 삼성화재가 아니다)."""
    key = re.sub(r"\s+", "", name or "").lower()
    return next((c for c, names in ALIASES.items() if key in names), None)


def _grams(text: str) -> Counter:
    """띄어쓰기를 뺀 두 글자씩. 조사 · 띄어쓰기가 달라도 맞는다."""
    out: Counter = Counter()
    for word in re.findall(r"[가-힣]+|[a-z]+|\d+", text.lower()):
        out.update([word] if len(word) == 1 or not "가" <= word[0] <= "힣" else [word[i:i + 2] for i in range(len(word) - 1)])
    return out


def _overlap(query: str, text: str) -> int:
    grams = _grams(text)
    return sum(1 for g in _grams(query) if g in grams)


def _allowed(meta: dict, generation: int | None, company: str | None) -> bool:
    if generation is not None and meta.get("generation") != generation:
        return False
    return meta.get("company") in (STANDARD, company_name(company))


def _candidates(query: str, generation: int | None, company: str | None, k: int) -> list[dict]:
    """세대 · 회사로 거른 조각 가운데 비슷한 것 위 k개. ※ DB 검색으로 바꿀 자리"""
    rows = [c for c in fake_chunks.CHUNKS if _allowed(c["meta"], generation, company)]
    grams = [_grams(c["text"]) for c in rows]
    seen = Counter(g for gs in grams for g in gs)
    idf = {g: math.log(1 + len(rows) / n) for g, n in seen.items()}
    q = _grams(query)
    total = sum(idf.get(g, math.log(1 + len(rows))) for g in q) or 1.0
    scored = [(sum(idf[g] for g in q if g in gs) / total, -i) for i, gs in enumerate(grams)]
    return [rows[-i] for score, i in sorted(scored, reverse=True)[:k] if score >= MIN_SCORE]


def _same_doc(source: str) -> list[dict]:
    """한 문서의 조각. ※ DB 검색으로 바꿀 자리. documents.csv는 std/STD-05…처럼 폴더를 붙여 적기도 해서 파일 이름만 비교한다."""
    name = source.rsplit("/", 1)[-1]
    return [c for c in fake_chunks.CHUNKS if c["source"].rsplit("/", 1)[-1] == name]


def _referred(chunk: dict, query: str) -> list[dict]:
    """refs가 가리키는 같은 문서 · 같은 약관의 조항. 여럿이면 질문과 비슷한 것부터."""
    m = chunk["meta"]
    rows = [c for c in _same_doc(chunk["source"])
            if c["meta"]["policy_type"] == m["policy_type"] and c["meta"].get("clause_no") in m.get("refs", [])]
    return sorted(rows, key=lambda c: -_overlap(query, c["text"]))[:REFS_PER_HIT]


def search(query: str, generation: int | None = None, company: str | None = None, k: int = 5) -> list[dict]:
    """비슷한 조각 위 k개 + 그 조각들이 가리키는 조항. 회사를 모르면 표준약관만 본다."""
    hits = _candidates(query, generation, company, k)
    out = {c["chunk_id"]: c for c in hits}
    for c in hits:
        for r in _referred(c, query):
            out.setdefault(r["chunk_id"], r)
    return list(out.values())


def at_page(source: str, page: int, hint: str = "", clause_no: str | None = None, words: tuple | list = ()) -> dict | None:
    """규칙표의 근거(문서 · 쪽 · 조항)에 있는 조각 하나. 여럿이면 hint와 가장 비슷한 것.

    조항 번호가 다르거나 words(치료 이름들)가 하나도 없으면 다른 내용이라 쓰지 않는다. 맞는 조각이 없으면 None
    """
    words = [re.sub(r"\s+", "", w).upper() for w in words]
    rows = [c for c in _same_doc(source) if c["page"] == page and clause_no in (None, c["meta"].get("clause_no"))
            and (not words or any(w in re.sub(r"\s+", "", c["text"]).upper() for w in words))]
    return max(rows, key=lambda c: _overlap(hint, c["text"]), default=None)
