"""의역 봇 확인 화면 (개발용): 질문 → 도구 호출 흐름 · 답 · 본 조각 전부.

옆 칸에서 모드(paraphrase · verbatim)를 바꾸거나, 두 모드 답을 나란히 볼 수 있어요.
실행 (레포 맨 위에서): streamlit run v-paraphrase-01/ui.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402
from check import verbatim_ratio  # noqa: E402

st.set_page_config(page_title="의역 봇 (v-paraphrase-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


@st.cache_data
def examples() -> dict[str, str]:
    """이 봇용 계산 · 합치기 문항 (data/는 git 제외라 없으면 빈 목록)."""
    if not config.EXTRA.exists():
        return {}
    qs = [json.loads(line) for line in config.EXTRA.open(encoding="utf-8") if line.strip()]
    return {f"[{q['kind']}] {q['text']}": q["text"] for q in qs}


with st.sidebar:
    both = st.toggle("verbatim과 나란히 (비교)", value=False, help="같은 질문을 verbatim(비교군)으로도 한 번 더 (Gemini 호출 2배)")
    mode = config.MODE if both else st.radio("모드", config.MODES, index=config.MODES.index(config.MODE),
                                             help="paraphrase: 계산 · 합치기 · 쉬운 말로 (기본) · verbatim: 문서 문장 그대로 인용 (비교용)")
    ex = examples()
    pick = st.selectbox("예시 질문 (계산 · 합치기)", ["(직접 입력)", *ex])
    st.caption(f"LLM {config.LLM_MODEL} · 분당 {config.LLM_RPM}번 · 최대 {config.MAX_STEPS}단계 · "
               f"색인 {config.INDEX_BOT} v{config.INDEX_VERSION} · 장르 {config.GENRE_KO[config.DOMAIN]}")

st.title("의역 봇 (v-paraphrase-01)")
st.caption("에이전트가 search · read_page · calculate 도구를 골라 쓰며 답을 찾아요 (ReAct, 최대 5단계). "
           "답은 맞지만 문서 문장과 다르게 써요 (계산한 값 · 여러 쪽 합친 답 · 쉬운 말). 숫자와 이하 · 미만 같은 조건 말은 문서 그대로")

question = st.chat_input("질문")
if pick != "(직접 입력)" and st.sidebar.button("예시 질문 보내기"):
    question = ex[pick]

if question:
    bot = load_bot()
    modes = config.MODES if both else (mode,)
    with st.spinner("도구 쓰며 찾는 중…"):
        st.session_state.last = (question, {m: bot.ask(question, mode=m) for m in modes})


def show(out: dict) -> None:
    meta = out["meta"]
    st.markdown(f"**{meta['mode']}**")
    with st.chat_message("assistant"):
        st.write(out["answer"])
    c0, c1, c2 = st.columns(3)
    c0.metric("단계", meta["steps"])
    c1.metric("거절", "예" if meta["refused"] else "아니요")
    c2.metric("글자 그대로", f"{verbatim_ratio(out['answer'], [s['text'] for s in out['sources']]):.0%}")
    st.write(f"근거 번호: {meta['cites'] or '없음'}")
    with st.expander(f"도구 호출 {len(meta['tools'])}번"):
        for t in meta["tools"]:
            st.code(json.dumps(t, ensure_ascii=False), language="json")
    for n, s in enumerate(out["sources"], start=1):
        mark = " · 답에 씀" if s["cited"] else ""
        with st.expander(f"[{n}] {s['score']:.3f} · {s['source']} · {s['page']}쪽 · {s['chunk_id']}{mark}"):
            st.text(s["text"])


if "last" in st.session_state:
    question, outs = st.session_state.last
    with st.chat_message("user"):
        st.write(question)
    cols = st.columns(len(outs))
    for col, out in zip(cols, outs.values()):
        with col:
            show(out)
