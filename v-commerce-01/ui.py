"""커머스 봇 확인 화면 (개발용): 질문 → 답 · 근거 5개 · 유사도 순서.

실행 (레포 맨 위에서): streamlit run v-commerce-01/ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

st.set_page_config(page_title="커머스 봇 (v-commerce-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


st.title("커머스 봇 · 표 못 읽음")
st.caption("pypdf 글자만 색인 (OCR · 표 처리 없음) → KURE 벡터 5개 → gemma-4-31b-it")
question = st.text_input("질문", "세탁기 품질보증기간은 얼마예요?")
if st.button("묻기") and question.strip():
    bot = load_bot()
    with st.spinner("검색 · 답 만드는 중…"):
        out = bot.ask(question)
    st.markdown(out["answer"])
    st.write(f"근거 번호: `{out['meta']['cites']}` · 거절: **{out['meta']['refused']}** · LLM: `{out['llm']}`")
    st.subheader("근거 5개 (유사도 높은 순)")
    for n, s in enumerate(out["sources"], start=1):
        with st.expander(f"[{n}] {s['source']} · {s['page']}쪽 · {s['chunk_id']} · 거리 {s.get('distance', 0):.3f}"):
            st.text(s["text"])
