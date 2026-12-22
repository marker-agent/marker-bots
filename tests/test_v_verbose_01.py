"""교육 봇 (v-verbose-01) 검사. 키 · DB 없이 근거 번호 정리 · 청크 형식 · 그래프 모양만 본다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-verbose-01"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_verbose_01_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # LangGraph가 State 타입 힌트를 읽을 때 필요
    spec.loader.exec_module(mod)
    return mod


answer = load("answer")
textprep = load("textprep")

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


def test_inline_cites_kept_and_unknown_dropped():
    text, cites = answer.format_answer({"status": "answer", "text": "적을 수 있어요[3][13]. 다만 예외가 있어요[1]."}, {1, 3})
    assert text == "적을 수 있어요[3]. 다만 예외가 있어요[1]." and cites == [1, 3]


def test_not_found_is_a_refusal_m0_can_detect():
    text, cites = answer.format_answer({"status": "not_found", "text": "아마 될 거예요[2]"}, {2})
    assert text == answer.NOT_FOUND.replace("{genre}", "교육") and cites == [] and M0_REFUSAL.search(text)


def test_empty_text_is_a_refusal():
    assert answer.format_answer({"status": "answer", "text": " "}, {1}, "공공")[0] == answer.NOT_FOUND.replace("{genre}", "공공")


def test_chunk_id_and_exclude_pages():
    assert textprep.chunk_id("EDU-D06", 12, 1) == "edu06-p12-c1"
    assert textprep.chunk_id("EDU-D07", 3, 2, ocr=True) == "edu07-p3-o2"
    assert textprep.exclude_pages("49-57") == set(range(49, 58))
    assert textprep.exclude_pages("3, 5-6") == {3, 5, 6} and textprep.exclude_pages("") == set()


def test_irrelevant_notes_are_left_out_and_numbered_by_code():
    notes = [{"n": 2, "source": "B.pdf", "page": 9, "summary": "[2] 관련 없음."},
             {"n": 1, "source": "A.pdf", "page": 5, "summary": "체험활동은 특기사항에 적어요."}]
    assert textprep.is_irrelevant(notes[0]["summary"]) and not textprep.is_irrelevant(notes[1]["summary"])
    assert textprep.format_notes(notes) == "[1] (A.pdf 5쪽) 체험활동은 특기사항에 적어요."


def test_graph_shape():
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    sys.path.insert(0, str(BOT))
    try:
        bot = load("bot")
    finally:
        sys.path.remove(str(BOT))
    edges = {(e.source, e.target) for e in bot.app.get_graph().edges}
    assert edges == {("__start__", "retrieve"), ("retrieve", "summarize"), ("retrieve", "reduce"),
                     ("summarize", "reduce"), ("reduce", "__end__")}
    # 장르를 바꾸면 거절 문장의 장르 이름이 따라가고, 교육이 아니면 '학생 · 학부모'를 쓰지 않는다
    assert bot.REDUCE_SYSTEM.startswith("너는 {genre} 안내 상담원") and "학부모" not in str(bot.ReplyAny.model_json_schema())
    for genre, name in (("education", "교육"), ("public", "공공")):
        bot.config.set_genre(genre)
        assert f"가진 {name} 안내 문서" in bot.reduce({"question": "q", "notes": []})["reply"]["final"]
