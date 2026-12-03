"""korag 행정 실험용 챗봇: 설정과 공통 함수.

- 문서: data/korag의 행정(administration) PDF 전부 (train + validation, 108개)
- 최종 대상이 아니라 MARKER m0가 수치를 뽑아 보는 테스트용
- 프롬프트는 v1 · v2 모두 같은 한 줄 (검색만 비교하려고)
- 검색 단계 (한 단계에 하나씩만 바꿈)
    v1         : 벡터 검색 1개 (기준점)
    v2-k5      : 벡터 검색 5개
    v2-hybrid  : 벡터 20개 + 키워드(BM25) 20개 → 순위 합치기(RRF) → 후보 20개 → 위에서 5개
    v2-rerank  : v2-hybrid와 같은 후보 20개 → 리랭커로 다시 줄 세워 5개   ← 최종 v2
  v2-hybrid와 v2-rerank는 같은 후보를 받으니, 둘의 차이 = 리랭커만의 효과
"""

from __future__ import annotations

import json
import math
import re
from collections import Counter
from pathlib import Path

from dotenv import load_dotenv

# ── 위치 ──────────────────────────────────────────────
HERE = Path(__file__).resolve().parent
REPO = HERE.parent
KORAG = REPO / "data" / "korag"                     # fetch_korag.py가 받아 두는 곳 (git 제외)
CHROMA_DIR = REPO / ".chroma" / "korag-admin"        # ingest.py가 만드는 곳 (git 제외)
RESULTS = REPO / "data" / "korag-results"            # 저장한 답변 (git 제외)
load_dotenv(REPO / ".env")                           # GOOGLE_API_KEY

# ── 설정 ──────────────────────────────────────────────
CATEGORY = "administration"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 100
EMBEDDING_MODEL = "jhgan/ko-sroberta-multitask"     # 팀 v1과 같은 로컬 임베딩
RERANKER_MODEL = "Dongjin-kr/ko-reranker"           # 한국어 리랭커 (sentence-transformers CrossEncoder)
COLLECTION = "korag-admin"
CANDIDATES = 20                                      # 벡터 · 키워드 각각 20개, RRF로 합친 뒤에도 20개만 후보로
TOP_K = 5                                            # v2가 LLM에게 넘기는 조각 수
RRF_K = 60                                           # 순위 합치기 상수 (흔히 쓰는 값)
LLM_MODEL = "gemini-3.5-flash-lite"                 # 개발용 (하루 한도 따로)
STAGES = ["v1", "v2-k5", "v2-hybrid", "v2-rerank"]


def safe(name: str) -> str:
    """윈도에서 못 쓰는 글자를 _로 바꾸고 앞뒤 공백 · 점을 지운다 (fetch_korag.py가 PDF를 저장할 때 쓰는 규칙)."""
    name = Path(str(name).replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "unnamed"


def pdf_name(name: str) -> str:
    """저장되는 PDF 파일 이름. 질문의 source도 이 규칙으로 바꿔야 조각의 source와 맞는다."""
    name = safe(name)
    return name if name.lower().endswith(".pdf") else name + ".pdf"


def admin_pdfs() -> dict[str, Path]:
    """행정 PDF 이름 → 경로 (train과 validation에 같은 파일이 있으면 하나만)."""
    out: dict[str, Path] = {}
    for p in sorted((KORAG / "pdf").glob(f"*/{CATEGORY}/*.pdf")):
        out.setdefault(p.name, p)
    return out


def admin_questions(split: str = "validation") -> list[dict]:
    rows = [json.loads(line) for line in open(KORAG / "qa" / f"{split}.jsonl", encoding="utf-8")]
    out = [r for r in rows if r["category"] == CATEGORY and r.get("answer") and r.get("pages")]
    for r in out:  # 저장한 PDF 이름과 같은 규칙으로 (korag 원본 3개는 끝에 줄바꿈이 붙어 있음)
        r["source"] = pdf_name(r["source"])
    return out


def check_sources(split: str = "validation") -> list[str]:
    """정답 파일 이름이 저장한 PDF에 다 있는지. 없는 이름 목록을 돌려준다 (비어 있어야 정상)."""
    names = set(admin_pdfs())
    return sorted({q["source"] for q in admin_questions(split)} - names)


def split_questions(part: str) -> list[dict]:
    """splits.json의 tune(튜닝용) 또는 test(시험용) 질문. 시험용은 설정을 확정한 뒤에만 연다."""
    ids = set(json.loads((HERE / "splits.json").read_text(encoding="utf-8"))[part])
    return [q for q in admin_questions("validation") if q["id"] in ids]


_store = _reranker = _llm = _bm25 = None


def store():
    global _store
    if _store is None:
        from langchain_chroma import Chroma
        from langchain_huggingface import HuggingFaceEmbeddings

        _store = Chroma(
            collection_name=COLLECTION,
            embedding_function=HuggingFaceEmbeddings(model_name=EMBEDDING_MODEL),
            persist_directory=str(CHROMA_DIR),
        )
    return _store


def reranker():
    global _reranker
    if _reranker is None:
        from sentence_transformers import CrossEncoder

        _reranker = CrossEncoder(RERANKER_MODEL, max_length=512)
    return _reranker


def llm():
    global _llm
    if _llm is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        # timeout: 네트워크가 끊겼을 때 한없이 기다리지 않게 (실제로 멈춘 적 있음)
        _llm = ChatGoogleGenerativeAI(model=LLM_MODEL, temperature=0, timeout=60, max_retries=1)
    return _llm


# ── 키워드 검색 (BM25, 라이브러리 없이 직접) ─────────────────
def tokenize(text: str) -> list[str]:
    """한글은 두 글자씩 겹쳐 자르고(형태소 분석기 없이), 숫자 · 영어는 단어 그대로."""
    tokens = []
    for word in re.findall(r"[가-힣]+|[A-Za-z]+|\d+(?:[.,]\d+)*", text):
        if re.fullmatch(r"[가-힣]+", word):
            tokens += [word] if len(word) == 1 else [word[i : i + 2] for i in range(len(word) - 1)]
        else:
            tokens.append(word.lower())
    return tokens


class BM25:
    """흔히 쓰는 BM25 점수: 질문 단어가 조각에 많이, 다른 조각에는 드물게 나올수록 높다."""

    def __init__(self, docs, k1: float = 1.5, b: float = 0.75):
        self.docs, self.k1, self.b = docs, k1, b
        self.tfs = [Counter(tokenize(d.page_content)) for d in docs]
        self.lens = [sum(tf.values()) for tf in self.tfs]
        self.avg = sum(self.lens) / max(1, len(self.lens))
        df = Counter(t for tf in self.tfs for t in tf)
        n = len(docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def search(self, query: str, k: int):
        q = [t for t in set(tokenize(query)) if t in self.idf]
        scores = []
        for i, tf in enumerate(self.tfs):
            s = 0.0
            for t in q:
                f = tf.get(t, 0)
                if f:
                    s += self.idf[t] * f * (self.k1 + 1) / (f + self.k1 * (1 - self.b + self.b * self.lens[i] / self.avg))
            scores.append(s)
        top = sorted(range(len(scores)), key=lambda i: scores[i], reverse=True)[:k]
        return [self.docs[i] for i in top if scores[i] > 0]


def bm25() -> BM25:
    global _bm25
    if _bm25 is None:
        from langchain_core.documents import Document

        got = store().get(include=["documents", "metadatas"])
        docs = [Document(id=i, page_content=t, metadata=m) for i, t, m in zip(got["ids"], got["documents"], got["metadatas"])]
        _bm25 = BM25(docs)
    return _bm25


# ── 검색 단계 ─────────────────────────────────────────
def rrf(*ranked_lists, k: int = RRF_K):
    """순위 합치기: 여러 검색 결과에서 높은 순위일수록 1/(60+순위) 점수를 더한다."""
    score, keep = Counter(), {}
    for docs in ranked_lists:
        for rank, d in enumerate(docs, 1):
            cid = d.metadata["chunk_id"]
            score[cid] += 1 / (k + rank)
            keep[cid] = d
    return [keep[cid] for cid, _ in score.most_common()]


def hybrid_candidates(question: str):
    merged = rrf(store().similarity_search(question, k=CANDIDATES), bm25().search(question, CANDIDATES))
    return merged[:CANDIDATES]


def retrieve(question: str, stage: str = "v2-rerank"):
    if stage == "v1":
        return store().similarity_search(question, k=1)
    if stage == "v2-k5":
        return store().similarity_search(question, k=TOP_K)
    if stage == "v2-hybrid":
        return hybrid_candidates(question)[:TOP_K]
    if stage == "v2-rerank":
        cands = hybrid_candidates(question)
        scores = reranker().predict([(question, d.page_content) for d in cands])
        return [d for _, d in sorted(zip(scores, cands), key=lambda x: x[0], reverse=True)[:TOP_K]]
    raise ValueError(f"모르는 단계: {stage} ({', '.join(STAGES)})")


# ── 답하기 (v1 · v2 같은 프롬프트) ──────────────────────
PROMPT = "다음 자료를 보고 질문에 답하세요.\n\n자료:\n{context}\n\n질문: {question}"


def stage_of(version: str) -> str:
    return {"v1": "v1", "v2": "v2-rerank"}.get(version, version)


def ask(question: str, version: str = "v2", docs=None) -> dict:
    """docs를 주면 검색을 건너뛴다 (collect.py가 재시도할 때 리랭커를 다시 돌리지 않으려고)."""
    from langchain_core.output_parsers import StrOutputParser
    from langchain_core.prompts import ChatPromptTemplate

    if docs is None:
        docs = retrieve(question, stage_of(version))
    chain = ChatPromptTemplate.from_template(PROMPT) | llm() | StrOutputParser()
    answer = chain.invoke({"context": "\n\n".join(d.page_content for d in docs), "question": question})
    # text: 시험용 봇이라 조각 내용도 같이 줌 (MARKER가 "봇이 본 조각에 정답이 있었나"를 바로 확인하게)
    sources = [{"source": d.metadata["source"], "page": d.metadata["page"], "chunk_id": d.metadata["chunk_id"], "text": d.page_content} for d in docs]
    return {"answer": answer, "sources": sources}


if __name__ == "__main__":
    import sys

    q = " ".join(sys.argv[1:]) or "2023년 공공기관의 총 당기순손실은 얼마인가?"
    print(json.dumps(ask(q), ensure_ascii=False, indent=2))
