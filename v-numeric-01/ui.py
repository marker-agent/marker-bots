"""계산기 봇 확인 화면 (개발용): 질문 → 답 · 뽑은 숫자 · 근거 5개.

실행 (레포 맨 위에서): streamlit run v-numeric-01/ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402

st.set_page_config(page_title="계산기 봇 (v-numeric-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


st.title(f"계산기 봇 · {config.GENRE_NAME}")
st.caption("말은 안 하고 숫자만. LLM은 뽑기만, 계산 · 답 문장은 코드")
question = st.text_input("질문", "학교 근처에서 굴착기로 한 달 동안 공사를 하려는데, 미리 신고해야 하나요?")
if st.button("묻기") and question.strip():
    bot = load_bot()
    with st.spinner("검색 · 뽑는 중…"):
        out = bot.ask(question)
    st.code(out["answer"], language=None)
    meta = out["meta"]
    st.write(f"거절: **{meta['refused']}** · op: `{meta['op']}` · 예/아니요: `{meta['yesno']}` · TERSE: `{meta['terse']}`")
    if meta["values"]:
        st.table(meta["values"])
    if meta.get("quote"):
        st.caption(f"LLM이 고른 근거 문장: {meta['quote']}")
    st.subheader("근거 5개")
    for n, s in enumerate(out["sources"], start=1):
        with st.expander(f"[{n}] {s['source']} · {s['page']}쪽 · {s['chunk_id']}" + (" · OCR" if s["ocr"] else "")):
            st.text(s["text"])
