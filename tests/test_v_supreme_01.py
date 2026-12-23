"""공공 봇 (v-supreme-01) 검사. 키 · Chroma 없이 답 모양 · 글 다듬기 · 그래프 모양만 본다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-supreme-01"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_supreme_01_{name}", BOT / f"{name}.py")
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


def test_chunk_id_follows_genre_of_doc():
    assert textprep.chunk_id("PUB-D08 소음ㆍ진동.pdf", 23, 1) == "pub08-p23-c1"  # 공공 조각 id는 예전 그대로
    assert textprep.chunk_id("COM-D15 소비자분쟁해결기준 별표2.pdf", 4, 2, ocr=True) == "com15-p4-o2"
    assert textprep.chunk_id("FIN-D03 예금자보호.pdf", 1, 1) == "fin03-p1-c1"


def test_exclude_pages():
    assert textprep.exclude_pages("3,5-6") == {3, 5, 6}
    assert textprep.exclude_pages("") == set()


def test_not_found_follows_genre_and_m0_still_detects():
    out = answer.format_answer({"status": "not_found", "text": "", "cites": []}, 5, genre_name="커머스")
    assert "커머스 안내 문서" in out and M0_REFUSAL.search(out)
    assert answer.format_answer({"status": "not_found", "text": "", "cites": []}, 5) == answer.NOT_FOUND


def test_genre_switch_and_prompts():
    config = load("config")
    for genre, name, prefix in (("public", "공공", "pub"), ("commerce", "커머스", "com")):
        config.set_genre(genre)
        assert (config.GENRE_NAME, config.ID_PREFIX) == (name, prefix)
        assert config.PDF_DIR.parent.name == f"marker-rag-dec2026-{genre}"
    src = (BOT / "bot.py").read_text(encoding="utf-8")
    assert '공공 안내' not in src and src.count('.replace("{genre}", config.GENRE_NAME)') == 2


def test_strip_lines_keeps_number_cells_in_middle():
    page = "12\n내용연수\n스커트\n3\n4\n4\n일수\n365\n- 13 -"
    assert textprep.strip_lines(page, set()) == "내용연수\n스커트\n3\n4\n4\n일수\n365"  # 첫 줄 · 끝 줄 쪽 번호만 지움


def test_doc_key_rejects_unknown_file_name():
    import pytest

    with pytest.raises(ValueError):
        textprep.doc_key("이커머스 솔루션 소개자료.pdf")  # 예전엔 pub00으로 공공에 섞임
