"""약관 조각 검색: 세대 · 회사로 먼저 거르고, 비슷한 글을 찾고, `refs`가 가리키는 조항도 붙인다.

색인은 Postgres chatbot.chunk의 `v-insurance-01` 행 (insurance/로 넣음, #132). 글과 meta는 처음 한 번 읽어 두고, 벡터 비교만 DB에서 한다.
벡터(KURE-v1)만으로는 "MRI 한도"처럼 낱말이 중요한 질문을 놓쳐서, 두 글자씩 겹치는 정도로도 줄을 세워 둘을 합친다 (RRF).
무거운 라이브러리는 쓰는 함수 안에서 불러온다. 테스트는 `_load` · `_similar`를 바꿔 끼워 DB 없이 돈다.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from datetime import date
from functools import lru_cache
from threading import Lock

import config

STANDARD = "표준"  # 표준약관은 어느 회사 가입자에게나 근거로 쓴다
ALIASES = {"삼성화재": ("삼성", "삼성화재", "삼성화재해상보험"), "현대해상": ("현대", "현대해상", "현대해상화재보험"),
           "DB손해보험": ("db", "디비", "db손보", "디비손보", "db손해보험", "디비손해보험", "동부화재")}
REFS_PER_HIT = 2  # 조각 하나에 붙이는 "가리키는 조항" 수
POOL = 20  # 벡터 · 낱말 검색에서 각각 가져와 합칠 수
RRF_K = 60
MIN_SIMILARITY = 0.38  # 가장 비슷한 조각도 이보다 낮으면 상관없는 질문 (12/30: 상관있는 질문은 0.43 이상, "김치찌개" 등은 0.33 이하)
SKIP_POLICY = ("앞부분", "상품 안내", "요약서", "관련 법규")  # 약관 본문이 아니다. 요약서를 두면 회사를 말했을 때 조항을 밀어낸다
KEEP_APPENDIX = ("용어의 정의", "적립이율", "보상하지 않는 질병")  # 별표는 이것만 본다 (나머지는 장해분류표 · 법령 별표)
SAME_TEXT = 0.85  # 같은 회사의 다른 판본에서 이만큼 겹치면 같은 조항으로 보고 하나만 쓴다
WHERE = "bot = %s and chunk_version = %s and embed_model = %s"
_lock = Lock()  # 모델 · 색인을 한 번만 읽게


# ── DB · 임베딩 ──
def _query(sql: str, params: tuple) -> list[tuple]:
    import psycopg

    url = os.getenv("DATABASE_URL")
    if not url:
        raise RuntimeError("DATABASE_URL이 없어요. .env에 넣어 주세요.")
    with psycopg.connect(url, connect_timeout=15) as conn:
        return conn.execute(sql, params).fetchall()


def _key() -> tuple:
    return (config.INDEX_BOT, config.INDEX_VERSION, config.EMBED_MODEL)


@lru_cache(maxsize=1)
def _load() -> list[dict]:
    """이 봇 색인의 글 · meta 전부 (벡터는 빼고). 색인을 바꾸면 봇을 다시 켜야 한다."""
    rows = _query(f"select id, source, page, content, meta from chatbot.chunk where {WHERE} order by id", _key())
    if not rows:
        raise RuntimeError(f"색인이 비어 있어요: {_key()}")
    return [{"chunk_id": i, "source": s, "page": p, "text": t, "meta": m} for i, s, p, t, m in rows]


@lru_cache(maxsize=1)
def _model():
    import torch
    from sentence_transformers import SentenceTransformer

    device = "cuda" if torch.cuda.is_available() else "mps" if torch.backends.mps.is_available() else "cpu"
    return SentenceTransformer(config.EMBED_MODEL, device=device)


def _similar(query: str, ids: list[str], k: int) -> list[tuple[str, float]]:
    """ids 가운데 뜻이 비슷한 것 위 k개 (조각 id, 코사인 유사도)."""
    with _lock:
        vec = _model().encode(query, normalize_embeddings=True).tolist()
    q = "[" + ",".join(f"{x:.7g}" for x in vec) + "]"
    return [(i, float(sim)) for i, sim in _query(
        f"select id, 1 - (embedding <=> %s::vector) from chatbot.chunk where {WHERE} and id = any(%s)"
        " order by embedding <=> %s::vector limit %s", (q, *_key(), ids, q, k))]


def _rows() -> list[dict]:
    with _lock:
        return _load()


# ── 거르기 · 줄 세우기 ──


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


def _allowed(meta: dict, generation: int | None, company: str | None, today: str) -> bool:
    if generation is not None and meta.get("generation") != generation:
        return False
    if (meta.get("effective_date") or "") > today:  # 아직 시행 전인 표준약관 (2027-01-01 시행본)
        return False
    policy = (meta.get("policy_type") or "").split(" · ")[0]
    if policy in SKIP_POLICY or (policy == "별표" and not any(t in (meta.get("clause_title") or "") for t in KEEP_APPENDIX)):
        return False
    return meta.get("company") in (STANDARD, company_name(company))


def _by_words(query: str, rows: list[dict], k: int) -> list[str]:
    """질문과 두 글자씩 겹치는 정도 (드문 말일수록 크게) 위 k개의 id."""
    grams = [_grams(c["text"]) for c in rows]
    seen = Counter(g for gs in grams for g in gs)
    q = [g for g in _grams(query) if g in seen]
    scored = [(sum(math.log(1 + len(rows) / seen[g]) for g in q if g in gs), -i) for i, gs in enumerate(grams)]
    return [rows[-i]["chunk_id"] for score, i in sorted(scored, reverse=True)[:k] if score > 0]


def _is_copy(chunk: dict, picked: list[dict]) -> bool:
    """같은 회사 다른 판본의 같은 조항인가 (현대해상 4세대는 약관이 두 권이라 자리를 두 번 차지한다)."""
    mine = _grams(chunk["text"])
    for c in picked:
        if c["source"] != chunk["source"] and all(c["meta"].get(x) == chunk["meta"].get(x) for x in ("company", "clause_no")):
            other = _grams(c["text"])
            if sum((mine & other).values()) >= SAME_TEXT * max(sum(mine.values()), sum(other.values())):
                return True
    return False


def _candidates(query: str, generation: int | None, company: str | None, k: int) -> list[dict]:
    """세대 · 회사로 거른 조각 가운데 비슷한 것 위 k개. 뜻(벡터)과 낱말 순위를 합친다."""
    today = date.today().isoformat()
    rows = {c["chunk_id"]: c for c in _rows() if _allowed(c["meta"], generation, company, today)}
    near = _similar(query, list(rows), POOL) if rows else []
    if not near or near[0][1] < MIN_SIMILARITY:
        return []
    score: Counter = Counter()
    for ranked in ([i for i, _ in near], _by_words(query, list(rows.values()), POOL)):
        for rank, i in enumerate(ranked):
            score[i] += 1 / (RRF_K + rank + 1)
    out: list[dict] = []
    for i, _ in score.most_common():
        if len(out) == k:
            break
        if not _is_copy(rows[i], out):
            out.append(rows[i])
    return out


def _same_doc(source: str) -> list[dict]:
    return [c for c in _rows() if c["source"] == source]


def _referred(chunk: dict, query: str) -> list[dict]:
    """refs가 가리키는 같은 문서 · 같은 약관의 조항. 여럿이면 질문과 비슷한 것부터."""
    m = chunk["meta"]
    rows = [c for c in _same_doc(chunk["source"])
            if c["meta"].get("policy_type") == m.get("policy_type") and c["meta"].get("clause_no") in m.get("refs", [])]
    return sorted(rows, key=lambda c: -_overlap(query, c["text"]))[:REFS_PER_HIT]


def search(query: str, generation: int | None = None, company: str | None = None, k: int = 5) -> list[dict]:
    """비슷한 조각 위 k개 + 그 조각들이 가리키는 조항. 회사를 모르면 표준약관만 본다."""
    hits = _candidates(query, generation, company, k)
    out = {c["chunk_id"]: c for c in hits}
    for c in hits:
        for r in _referred(c, query):
            out.setdefault(r["chunk_id"], r)
    return list(out.values())


def at_page(source: str, page: int, hint: str = "", clause_no: str | None = None, words: tuple | list = (),
            strict: bool = True) -> dict | None:
    """규칙표의 근거(문서 · 쪽 · 조항)에 있는 조각 하나. 여럿이면 hint와 가장 비슷한 것.

    조항 번호가 다르거나 words(치료 이름들)가 하나도 없으면 다른 내용이라 쓰지 않는다. strict=False면 이름이 없어도 그 조항 안에서
    고른다 (여러 치료에 같이 쓰는 자기부담 · 한도 조항에는 치료 이름이 안 나온다). 맞는 조각이 없으면 None
    """
    words = [re.sub(r"\s+", "", w).upper() for w in words]
    rows = [c for c in _same_doc(source) if c["page"] == page and clause_no in (None, c["meta"].get("clause_no"))]
    named = [c for c in rows if any(w in re.sub(r"\s+", "", c["text"]).upper() for w in words)]
    return max(named or ([] if words and strict else rows), key=lambda c: _overlap(hint, c["text"]), default=None)
