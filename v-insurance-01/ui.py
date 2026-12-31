"""실손보험 챗봇 확인 화면 (개발용): 이어서 묻는 대화 + 아는 정보 · 계산 과정 · 근거 조항.

실행 (레포 맨 위에서): streamlit run v-insurance-01/ui.py
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import streamlit as st  # noqa: E402
from langchain_core.exceptions import ModelError  # noqa: E402
from openai import APIError  # noqa: E402

import config  # noqa: E402

STATUS = {"answer": "답함", "clarify": "되묻는 중", "refused": "거절 (근거 없음)",
          "out_of_scope": "안내 (답하지 않는 질문)", "unsupported": "안내 (다루지 않는 세대)"}

st.set_page_config(page_title="실손보험 챗봇 (v-insurance-01)", layout="wide")


@st.cache_resource
def load_bot():
    import bot

    return bot


def won(value) -> str:
    return f"{value:,}원" if isinstance(value, int) else "모름"


def plain(text: str) -> str:
    """'1~2만 원 … 3~4만 원'의 물결표가 취소선으로 보이지 않게."""
    return text.replace("~", "\\~")


def known(slots: dict) -> list[dict]:
    """아는 정보 표. 모르는 칸은 뺀다."""
    def when(kind: str) -> str:
        parts = [(slots.get(f"{kind}_{u}"), k) for u, k in (("year", "년"), ("month", "월"), ("day", "일"))]
        return " ".join(f"{v}{k}" for v, k in parts if v)

    switched = {True: "했음", False: "안 했음"}.get(slots.get("switched"))
    items = [f"{i.get('name') or '이름 모름'} ({won(i.get('amount'))})" for i in slots.get("items") or []]
    rows = [("가입 시기", when("join")), ("말한 세대", f"{slots['generation']}세대" if slots.get("generation") else None),
            ("전환 · 재가입", " ".join(filter(None, (switched, when("switch"))))), ("회사", slots.get("company")),
            ("입원 / 통원", slots.get("visit")), ("급여 / 비급여", slots.get("pay")), ("병원 종류", slots.get("hospital")),
            ("산정특례 대상", {True: "맞음", False: "아님"}.get(slots.get("severe"))),
            ("입원 일수", f"{slots['days']}일" if slots.get("days") else None),
            ("치료 (낸 금액)", ", ".join(items))]
    return [{"항목": k, "값": v} for k, v in rows if v]


def show_calcs(calcs: list[dict]) -> None:
    st.markdown("**계산 과정**")
    for c in calcs:
        if not c.get("ok"):
            st.write(f"계산하지 못함: {plain(c.get('reason') or '까닭 없음')}")
        for case in c.get("cases") or []:
            st.write(f"{case.get('hospital') or '병원 종류 상관없음'}: 돌려받는 돈 {won(case.get('refund'))} · 내 부담 {won(case.get('self'))}")
            st.text("\n".join(case.get("steps") or []))


def show_rules(rules: list[dict]) -> None:
    st.markdown("**쓴 보장 규칙**")
    for r in rules:
        head = " · ".join(str(x) for x in (f"{r.get('generation')}세대", r.get("pay"), r.get("group"), r.get("visit")) if x)
        st.write(head + ("" if r.get("covered", True) else " · 보상하지 않음"))
        if r.get("note"):
            st.caption(plain(r["note"]))
        for ref in r.get("refs") or []:
            st.caption(f"{ref.get('clause_no') or ''} {ref.get('clause_title') or ''} · {ref.get('source')} {ref.get('page')}쪽".strip())


def show_sources(sources: list[dict]) -> None:
    st.markdown("**근거 조항**")
    for n, s in enumerate(sources, start=1):
        with st.expander(f"[{n}] {s['source']} · {s['page']}쪽 · {s['chunk_id']}"):
            st.text(s.get("text") or "")


def show(out: dict) -> None:
    meta = out.get("meta") or {}
    st.markdown(plain(out["answer"]))
    st.caption(f"상태: {STATUS.get(meta.get('status'), meta.get('status') or '모름')} · 되물은 횟수: {meta.get('asked', 0)}")
    if rows := known(meta.get("slots") or {}):
        with st.expander("아는 정보"):
            st.table(rows)
    for key, draw in (("calcs", show_calcs), ("rules", show_rules)):
        if meta.get(key):
            draw(meta[key])
    if out.get("sources"):
        show_sources(out["sources"])


if "sid" not in st.session_state:
    st.session_state.sid, st.session_state.turns = uuid.uuid4().hex, []

st.title("실손보험 챗봇")
st.caption(f"4 · 5세대 실손 약관으로 답하고, 정보가 빠지면 되물음 · LLM {config.LLM_MODEL}")
if st.button("새 대화"):
    st.session_state.sid, st.session_state.turns = uuid.uuid4().hex, []

for turn in st.session_state.turns:
    st.chat_message("user").write(plain(turn["q"]))
    with st.chat_message("assistant"):
        show(turn["out"])

if question := st.chat_input("예: 도수치료 받았는데 얼마 돌려받아요?"):
    st.chat_message("user").write(plain(question))
    with st.chat_message("assistant"):
        try:
            with st.spinner("답을 만드는 중"):
                result = load_bot().ask(question, st.session_state.sid)
        except (ModelError, APIError) as e:
            st.error(f"LLM 호출 실패, 잠시 뒤 다시 시도하세요: {e}")
        else:
            show(result)
            st.session_state.turns.append({"q": question, "out": result})
