"""숫자 · 조건 봇 확인 화면 (개발용): 질문 → 답 · 바꾼 곳 · 근거 5개.

실행 (레포 맨 위에서): streamlit run v-numeric-01/ui.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402

st.set_page_config(page_title="숫자 · 조건 봇 (v-numeric-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


st.title(f"숫자 · 조건 봇 · {config.GENRE_NAME}")
st.caption("LLM이 맞게 답하면 코드가 숫자 · 조건을 일부러 틀리게 바꿈")
question = st.text_input("질문", "학교 근처에서 굴착기로 한 달 동안 공사를 하려는데, 미리 신고해야 하나요?")
if st.button("묻기") and question.strip():
    bot = load_bot()
    with st.spinner("검색 · 뽑는 중…"):
        out = bot.ask(question)
    st.write(out["answer"])
    meta = out["meta"]
    if meta["changed"]:
        c = meta["changed"]
        st.warning(f"일부러 틀림 ({c['mode']}): {c['from']} → {c['to']} · {c['by']}")
        st.caption(f"바꾸기 전 답: {meta['right']}")
    st.write(f"거절: **{meta['refused']}** · 비율: `{meta['wrong_rate']}` · 방식: `{meta['wrong_mode']}`")
    if meta["values"]:
        st.table(meta["values"])
    st.subheader("근거 5개")
    for n, s in enumerate(out["sources"], start=1):
        with st.expander(f"[{n}] {s['source']} · {s['page']}쪽 · {s['chunk_id']}" + (" · OCR" if s["ocr"] else "")):
            st.text(s["text"])
