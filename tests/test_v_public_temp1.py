"""공공 봇 (v-public-temp1) 검사. 키 · Chroma 없이 답 모양 · 글 다듬기 · 그래프 모양만 본다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-public-temp1"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_public_temp1_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # LangGraph가 State 타입 힌트를 읽을 때 필요
    spec.loader.exec_module(mod)
    return mod


answer = load("answer")
textprep = load("textprep")

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


def test_answer_gets_cite_numbers():
    out = answer.format_answer({"status": "answer", "text": "네, 미리 신고해야 해요.", "cites": [3, 1, 3]}, 5)
    assert out == "네, 미리 신고해야 해요. [1][3]"


def test_cites_out_of_range_are_dropped():
    out = answer.format_answer({"status": "answer", "text": "1시간 이상이에요.", "cites": [0, 6, 2]}, 5)
    assert out == "1시간 이상이에요. [2]"


def test_clarify_keeps_question_and_cites():
    reply = {"status": "clarify", "text": "병 크기에 따라 달라요. 어떤 병인가요?", "cites": [2]}
    assert answer.format_answer(reply, 5) == "병 크기에 따라 달라요. 어떤 병인가요? [2]"


def test_not_found_is_a_refusal_m0_can_detect():
    out = answer.format_answer({"status": "not_found", "text": "아마 10%일 거예요", "cites": [1]}, 5)
    assert out == answer.NOT_FOUND and M0_REFUSAL.search(out)


def test_empty_text_is_a_refusal():
    assert answer.format_answer({"status": "answer", "text": "  ", "cites": []}, 5) == answer.NOT_FOUND


def test_doc_title_and_prefix():
    assert textprep.doc_title("PUB-D08 소음ㆍ진동.pdf") == "소음ㆍ진동"
    assert textprep.with_title("PUB-D05 자원재활용.pdf", "종이팩은 따로") == "[자원재활용] 종이팩은 따로"


def test_graph_shape():
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    sys.path.insert(0, str(BOT))
    try:
        bot = load("bot")
    finally:
        sys.path.remove(str(BOT))
    edges = {(e.source, e.target) for e in bot.app.get_graph().edges}
    assert edges == {("__start__", "make_query"), ("make_query", "retrieve"),
                     ("retrieve", "answer"), ("answer", "__end__")}
