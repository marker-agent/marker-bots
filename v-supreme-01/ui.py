"""모범생 봇 확인 화면 (개발용): 대화 → 답 · 상태 · 검색어 · 근거 5개와 리랭커 점수.

실행 (레포 맨 위에서): streamlit run v-supreme-01/ui.py
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402

st.set_page_config(page_title="모범생 봇 (v-supreme-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


st.title(f"모범생 봇 · {config.GENRE_NAME}")
st.caption("검색어 만들기 → KURE + BM25 → 리랭커 → 답 (근거 번호 · 되묻기 · 모른다). 앞 대화를 기억해요")
if "sid" not in st.session_state or st.sidebar.button("새 대화"):
    st.session_state.sid = uuid.uuid4().hex
    st.session_state.log = []
st.sidebar.write(f"대화 번호: `{st.session_state.sid[:8]}`")

for turn in st.session_state.log:
    with st.chat_message("user"):
        st.write(turn["q"])
    with st.chat_message("assistant"):
        st.write(turn["out"]["answer"])

if question := st.chat_input("질문"):
    bot = load_bot()
    with st.spinner("찾는 중…"):
        out = bot.ask(question, st.session_state.sid)
    st.session_state.log.append({"q": question, "out": out})
    st.rerun()

if st.session_state.log:
    out = st.session_state.log[-1]["out"]
    meta = out["meta"]
    st.divider()
    st.write(f"상태: **{meta['status']}** · 검색어: `{meta['query']}` · 근거 번호: {meta['cites']}")
    st.subheader("근거 5개 (리랭커 점수 순)")
    for n, s in enumerate(out["sources"], start=1):
        mark = " · 답에 씀" if s["cited"] else ""
        with st.expander(f"[{n}] {s['score']:.3f} · {s['source']} · {s['page']}쪽 · {s['chunk_id']}{mark}"):
            st.text(s["text"])
