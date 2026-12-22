"""교육 봇 확인 화면 (개발용): 질문 → 답 · 근거 번호 · 조각 12개의 유사도와 map 요약.

실행 (레포 맨 위에서): streamlit run v-verbose-01/ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402

st.set_page_config(page_title=f"{config.GENRE_NAME} 봇 (v-verbose-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


st.title(f"{config.GENRE_NAME} 봇 (수다쟁이)")
st.caption("KURE 벡터 12개 → 조각마다 요약 (gemma4:e2b) → 모아서 길게 답 (gpt-4o-mini). 앞 대화는 기억하지 않아요")

if question := st.chat_input("질문"):
    bot = load_bot()
    with st.spinner("요약 12번 + 답 쓰는 중…"):
        st.session_state.last = (question, bot.ask(question))

if "last" in st.session_state:
    question, out = st.session_state.last
    meta = out["meta"]
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"):
        st.write(out["answer"])
    st.divider()
    u = meta.get("usage") or {}
    st.write(f"상태: **{meta['status']}** · 근거 번호: {meta['cites']} · 답 {len(out['answer'])}자"
             f" · 토큰 {u.get('input_tokens', 0)} / {u.get('output_tokens', 0)}")
    st.subheader("조각 12개 (유사도 순)와 map 요약")
    for n, s in enumerate(out["sources"], start=1):
        mark = " · 답에 씀" if s["cited"] else ""
        with st.expander(f"[{n}] {s['score']:.3f} · {s['source']} · {s['page']}쪽 · {s['chunk_id']}{mark}"):
            st.markdown(f"**요약**: {s['summary']}")
            st.text(s["text"])
