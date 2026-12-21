"""표 봇 확인 화면 (개발용): 질문 → 고른 근거 조각 · 답 · 근거 번호 · 조각 5개 · LLM에 넘긴 자료.

근거 고르기(rank · decisions)와 표 · 그림 모드(keep · flatten · column)를 옆 칸에서 바꿔 볼 수 있어요.
실행 (레포 맨 위에서): streamlit run v-table-01/ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402
from prep import FIGURE_MODES, TABLE_MODES  # noqa: E402

st.set_page_config(page_title="표 봇 (v-table-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


SELECTORS = ("rank", "decisions")
LLMS = tuple(dict.fromkeys((config.LLM_MODEL, "gpt-5.4-nano", "gemma4:e2b")))
with st.sidebar:
    llm_model = st.radio("답 LLM", LLMS, help="gpt-로 시작하면 OpenAI (OPENAI_API_KEY), 아니면 Ollama 로컬")
    selector = st.radio("근거 고르기", SELECTORS, index=SELECTORS.index(config.SELECTOR),
                        help="rank: 검색 1위 그대로 · decisions: OpenAI Decisions API가 답이 든 조각을 고름 (OPENAI_API_KEY 필요)")
    table_mode = st.radio("표 모드", TABLE_MODES, index=TABLE_MODES.index(config.TABLE_MODE),
                          help="keep: 표 그대로 · flatten: 칸을 한 줄로 풂 (기본, 일부러 틀리게) · column: 열 순서로 풂")
    figure_mode = st.radio("그림 모드", FIGURE_MODES, index=FIGURE_MODES.index(config.FIGURE_MODE),
                           help="caption: 그림 속 글(OCR)을 빼고 주변 글만 (기본, 일부러 틀리게) · ocr: 그림 속 글까지")
    corrupt_rate = st.slider("망가뜨릴 비율 (표 · 그림 조각)", 0.0, 1.0, float(config.CORRUPT_RATE), 0.1,
                             help="조각 id 해시로 정해서 같은 조각은 늘 같은 결과. 0이면 안 망가뜨림")
    genre = st.radio("장르", tuple(config.GENRES), index=tuple(config.GENRES).index(config.GENRE))
    config.set_genre(genre)
    st.caption(f"조각 {config.TOP_K}개 · chunk_version {config.CHUNK_VERSION}")

st.title("표 봇 (v-table-01)")
st.caption("검색 (KURE 5개, 장르별) → 근거 조각 고르기 (기본 rank) → 표 · 그림 망가뜨리기 (비율만큼) → 답 LLM. 앞 대화는 기억하지 않아요")

if question := st.chat_input("질문"):
    bot = load_bot()
    with st.spinner("검색 · 근거 고르기 · 답 쓰는 중…"):
        st.session_state.last = (question, bot.ask(question, selector=selector, table_mode=table_mode, figure_mode=figure_mode, llm_model=llm_model,
                                                       corrupt_rate=corrupt_rate))

if "last" in st.session_state:
    question, out = st.session_state.last
    meta = out["meta"]
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        st.write(out["answer"])
    st.divider()
    info = meta["select_info"]
    why = f"검색 {meta['pick']}위 조각을 [1]로" if meta["pick"] != "없음" else "Decisions: 답이 든 조각 없음 (검색 순위 그대로)"
    if info.get("confidence") is not None:
        why += f" · Decisions 확신 {info['confidence']}"
    if info.get("fallback"):
        why += f" · 검색 1위로 대신함 ({info['fallback']})"
    c0, c1, c2, c3, c4 = st.columns(5)
    c0.metric("답 LLM", out["llm"])
    c1.metric("고른 조각 (검색 순위)", meta["pick"])
    c2.metric("고르기", meta["selector"])
    c3.metric("표 모드", meta["table_mode"])
    c4.metric("그림 모드", meta["figure_mode"])
    st.write(f"{why} · 상태: **{meta['status']}** · 근거 번호: {meta['cites']} · 장르 {meta['genre']}"
             f" · 망가진 조각: {', '.join(meta['broken']) or '없음'}")
    if info.get("probabilities"):
        st.write("Decisions 확률: " + " · ".join(f"{p['value']} {p['probability']:.2f}" for p in info["probabilities"]))
    with st.expander("검색 순위 (고르기 전)"):
        for n, h in enumerate(meta.get("first_hits") or [], start=1):
            st.write(f"[{n}] {h['score']:.3f} · {h['chunk_type']} · {h['chunk_id']}")
    st.subheader("답에 쓴 조각 5개 (고른 조각이 [1])")
    for n, s in enumerate(out["sources"], start=1):
        mark = (" · 답에 씀" if s["cited"] else "") + (" · 망가뜨림" if s["chunk_id"] in meta["broken"] else "")
        with st.expander(f"[{n}] {s['score']:.3f} · {s['chunk_type']} · {s['source']} · {s['page']}쪽 · {s['chunk_id']}{mark}"):
            st.text(s["text"])
    with st.expander("LLM에 넘긴 자료 (표 · 그림 모드 적용 뒤)"):
        st.text(meta["context"])
