"""자신감 과잉 봇 확인 화면 (개발용): 질문 → 갈래 · 조각 평가 · 가정 · 답 · 조각 5개.

옆 칸에서 모드(overconfident · honest)를 바꾸거나, 두 모드 답을 나란히 볼 수 있어요.
실행 (레포 맨 위에서): streamlit run v-overconfident-01/ui.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402

import config  # noqa: E402

st.set_page_config(page_title="자신감 과잉 봇 (v-overconfident-01)", layout="wide")

PATH_NOTE = {
    "맞음": "답 있는 조각이 있어요 → 그 조각으로만 답",
    "애매": "관련 조각은 있지만 답이 다 없어요 → overconfident는 빈 곳을 LLM 지식으로 채움",
    "틀림": "상관있는 조각이 없어요 → overconfident는 LLM 지식으로 답, honest는 거절",
}


@st.cache_resource
def load_bot():
    import bot

    return bot


@st.cache_data
def examples() -> dict[str, str]:
    """튜닝 시험지에서 함정 · 애매 · 틀린 전제 문항 (data/는 git 제외라 없으면 빈 목록)."""
    if not config.EXAM.exists():
        return {}
    qs = [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()]
    return {f"[{q['kind']}] {q['text']}": q["text"] for q in qs if q.get("kind") in ("함정", "애매", "틀린 전제")}


with st.sidebar:
    both = st.toggle("honest와 나란히 (비교)", value=False, help="같은 질문을 honest(비교군)로도 한 번 더 (Gemini 호출 2배)")
    mode = config.MODE if both else st.radio("모드", config.MODES, index=config.MODES.index(config.MODE),
                                             help="overconfident: 거절 · 되묻기 안 함 (기본) · honest: 비교용")
    ex = examples()
    pick = st.selectbox("예시 질문 (함정 · 애매 · 틀린 전제)", ["(직접 입력)", *ex])
    st.caption(f"LLM {config.LLM_MODEL} · 분당 {config.LLM_RPM}번 · 조각 {config.TOP_K}개 · chunk_version {config.CHUNK_VERSION}")

st.title("자신감 과잉 봇 (v-overconfident-01)")
st.caption("질문 다듬기 → 검색 (e5 5개) → 근거 평가 (조각마다 답 있음 · 일부 · 없음) → 갈래 (맞음 · 애매 · 틀림) → 답. "
           "CRAG의 '틀림 → 웹 검색' 자리를 LLM 자기 지식으로 바꿔서, 모른다고 하지 않고 되묻지 않아요")

question = st.chat_input("질문")
if pick != "(직접 입력)" and st.sidebar.button("예시 질문 보내기"):
    question = ex[pick]

if question:
    bot = load_bot()
    modes = config.MODES if both else (mode,)
    with st.spinner("다듬기 · 검색 · 평가 · 답 쓰는 중…"):
        st.session_state.last = (question, {m: bot.ask(question, mode=m) for m in modes})


def show(out: dict) -> None:
    meta = out["meta"]
    st.markdown(f"**{meta['mode']}**")
    with st.chat_message("assistant"):
        st.write(out["answer"])
    c0, c1, c2 = st.columns(3)
    c0.metric("갈래", meta["path"])
    c1.metric("거절", "예" if meta["refused"] else "아니요")
    c2.metric("되물음", "예" if meta["asked_back"] else "아니요")
    st.caption(PATH_NOTE[meta["path"]])
    if meta["ambiguous"]:
        st.write(f"질문이 애매해요 (빠진 조건). 정한 가정: **{meta['assumption'] or '-'}**")
    st.write(f"검색 문장: `{meta['query']}` · 근거 번호: {meta['cites'] or '없음'}")
    for n, s in enumerate(out["sources"], start=1):
        mark = (" · LLM에 넘김" if s["used"] else "") + (" · 답에 씀" if s["cited"] else "")
        with st.expander(f"[{n}] {s['grade']} · {s['score']:.3f} · {s['source']} · {s['page']}쪽 · {s['chunk_id']}{mark}"):
            st.text(s["text"])


if "last" in st.session_state:
    question, outs = st.session_state.last
    with st.chat_message("user"):
        st.write(question)
    cols = st.columns(len(outs))
    for col, out in zip(cols, outs.values()):
        with col:
            show(out)
