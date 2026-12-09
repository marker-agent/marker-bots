"""woong3e 봇 확인 화면 (Streamlit, 이슈 #44): 질문 · 답 · 검색 근거 · 유사도 · 버전 선택.

개발 확인용이에요 (MARKER 최종 화면 React와는 따로). 같은 화면에서 버전만 바꿔 끼워요.
각 버전 폴더의 bot.py를 그대로 불러서 ask()로 답을 받고, 근거 점수는 그 버전의 검색 부품으로 다시 계산해 보여 줘요.
봇 코드는 고치지 않아요 (v1은 읽기 전용).

실행 (레포 맨 위에서, .env에 GOOGLE_API_KEY, Chroma가 있어야 함):
    streamlit run viewer-woong3e/viewer.py
"""

from __future__ import annotations

import importlib.util
import json
import sys
from pathlib import Path
from threading import Lock

import numpy as np
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "data" / "allganize" / "finance" / "questions_finance.jsonl"  # 금융 공통 30 (공개)
SHOW_CANDIDATES = 5  # 근거 후보 몇 개까지 보여 줄지 (LLM에는 각 버전의 K개만 감)

# 버전 이름 → 폴더. 폴더마다 bot.py가 있고 ask(question) -> {answer, sources, llm}
VERSIONS = {
    "v3-finance (KURE-v1 + BM25)": "v3-woong3e",
    "v2-finance (ko-sroberta + BM25)": "v2-woong3e",
    "v1-finance (벡터 1개, 읽기 전용)": "v1-woong3e",
}
# 버전 폴더끼리 이름이 겹치는 모듈. 다른 버전을 불러오기 전에 sys.modules에서 비워야 섞이지 않는다
SHARED_NAMES = ("bot", "retrieval", "kure_store")
_import_lock = Lock()


@st.cache_resource(show_spinner="봇을 불러오는 중 (처음 한 번은 임베딩 모델을 올리느라 오래 걸려요)...")
def load_bot(folder: str):
    """폴더의 bot.py를 버전마다 다른 이름으로 불러온다. 결과는 화면이 꺼질 때까지 캐시."""
    path = ROOT / folder / "bot.py"
    with _import_lock:
        for name in SHARED_NAMES:
            sys.modules.pop(name, None)
        sys.path.insert(0, str(path.parent))
        try:
            spec = importlib.util.spec_from_file_location(f"{folder.replace('-', '_')}_bot", path)
            mod = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(mod)
            mod.viewer_retrieval = sys.modules.get("retrieval")  # v2 · v3의 검색 모듈 (rrf_fuse · tokenize · RRF_K)
        finally:
            sys.path.remove(str(path.parent))
            for name in SHARED_NAMES:
                sys.modules.pop(name, None)
    return mod


def cosine(store, question: str, ids: list[str]) -> dict[str, float]:
    """질문과 조각들의 코사인 유사도. Chroma 거리 방식(l2 · cosine)이 버전마다 달라서 직접 계산해 같은 잣대로 본다."""
    q = np.asarray(store.embeddings.embed_query(question), dtype=float)
    got = store.get(ids=ids, include=["embeddings"])
    vecs = np.asarray(got["embeddings"], dtype=float)
    sims = vecs @ q / (np.linalg.norm(vecs, axis=1) * np.linalg.norm(q))
    return dict(zip(got["ids"], sims.tolist()))


def candidates(bot, question: str) -> list[dict]:
    """검색 후보와 점수. v2 · v3은 bot.search(HybridSearch)의 벡터 · BM25 순위와 RRF를, v1은 벡터 검색만."""
    if hasattr(bot, "search"):  # v2 · v3
        s = bot.search
        retrieval = bot.viewer_retrieval
        vec, bm = s.vector_ids(question), s.bm25_ids(question)
        fused = retrieval.rrf_fuse([vec, bm])[:SHOW_CANDIDATES]  # bot.ask()가 쓰는 search()와 같은 순서
        bm_scores = dict(zip(s.ids, s.bm25.get_scores(retrieval.tokenize(question))))
        rrf = {d: sum(1.0 / (retrieval.RRF_K + r.index(d) + 1) for r in (vec, bm) if d in r) for d in fused}
        sims = cosine(s.store, question, fused)
        return [{
            "doc": s.docs[d], "cosine": sims.get(d), "rrf": rrf[d], "bm25": float(bm_scores[d]),
            "vec_rank": vec.index(d) + 1 if d in vec else None, "bm25_rank": bm.index(d) + 1 if d in bm else None,
        } for d in fused]
    store = bot.retriever.vectorstore  # v1
    docs = store.similarity_search(question, k=SHOW_CANDIDATES)
    sims = cosine(store, question, [d.id for d in docs])
    return [{"doc": d, "cosine": sims.get(d.id), "vec_rank": i} for i, d in enumerate(docs, start=1)]


def load_questions() -> list[dict]:
    if not QUESTIONS.exists():
        return []
    return [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]


def fmt(x, digits: int = 4) -> str:
    return "-" if x is None else f"{x:.{digits}f}" if isinstance(x, float) else str(x)


# ── 화면 ──────────────────────────────────────────────
st.set_page_config(page_title="woong3e 봇 확인", layout="wide")
st.title("woong3e 봇 확인 화면")

with st.sidebar:
    version = st.radio("버전", list(VERSIONS), index=0)
    folder = VERSIONS[version]
    st.caption(f"폴더: `{folder}/` · LLM에 넘기는 조각과 답은 그 폴더 bot.py의 ask() 그대로")
    questions = load_questions()
    picked = None
    if questions:
        labels = ["(직접 입력)"] + [f"{q['qid']} [{q['context_type']}] {q['question'][:40]}" for q in questions]
        i = st.selectbox("금융 공통 30에서 고르기", range(len(labels)), format_func=lambda j: labels[j])
        picked = questions[i - 1] if i else None

question = st.text_area("질문", value=picked["question"] if picked else "", height=80)
if picked:
    st.caption(f"정답 위치: {picked['target_file_name']} · {picked['target_page_no']}쪽 ({picked['context_type']})")

if st.button("묻기", type="primary", disabled=not question.strip()):
    bot = load_bot(folder)
    with st.spinner("답을 만드는 중..."):
        try:
            result = bot.ask(question.strip())
        except Exception as e:  # Gemini 503 · 429, Ollama 꺼짐 등. 화면은 살려 두고 이유만 보여 준다
            st.error(f"답을 받지 못했어요: {type(e).__name__}: {e}")
            st.stop()
        cands = candidates(bot, question.strip())

    st.subheader("답")
    st.write(result["answer"])
    st.caption(f"버전 {version} · LLM `{result.get('llm', '-')}`")

    used = {s["chunk_id"] for s in result["sources"]}
    st.subheader(f"검색 근거 (위 {len(cands)}개, LLM에 넘긴 조각 {len(used)}개)")
    hybrid = "rrf" in cands[0] if cands else False
    rows = []
    for rank, c in enumerate(cands, start=1):
        m = c["doc"].metadata
        row = {"순위": rank, "LLM에 넘김": "✅" if m.get("chunk_id") in used else "", "조각": m.get("chunk_id"),
               "문서": m.get("source"), "쪽": m.get("page"), "코사인 유사도": fmt(c["cosine"])}
        if hybrid:
            row |= {"벡터 순위": fmt(c["vec_rank"]), "BM25 점수": fmt(c["bm25"], 2),
                    "BM25 순위": fmt(c["bm25_rank"]), "RRF 점수": fmt(c["rrf"])}
        rows.append(row)
    st.dataframe(rows, hide_index=True, width="stretch", column_config={"문서": st.column_config.TextColumn(width="medium")})
    if hybrid:
        st.caption("순서는 RRF 점수(벡터 · BM25 순위마다 1/(60+순위) 더하기). 코사인 유사도는 참고용으로 같은 잣대로 다시 잰 값.")

    for rank, c in enumerate(cands, start=1):
        m = c["doc"].metadata
        mark = "✅ LLM에 넘김 · " if m.get("chunk_id") in used else ""
        with st.expander(f"{rank}. {mark}{m.get('source')} · {m.get('page')}쪽 · {m.get('chunk_id')}",
                         expanded=m.get("chunk_id") in used):
            st.text(c["doc"].page_content)
