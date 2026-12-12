"""계산기 봇 (v-public-temp2) 검사. 키 · Chroma · 봇 라이브러리 없이 계산 · 답 모양 · 글 다듬기만 본다."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

BOT = Path(__file__).resolve().parents[1] / "v-public-temp2"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_public_temp2_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


calc = load("calc")
textprep = load("textprep")

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


def v(value, unit="", qualifier="", src=1):
    return {"name": "x", "value": value, "unit": unit, "qualifier": qualifier, "src": src}


def test_ops():
    assert round(calc.OPS["growth"](100, 112.3), 1) == 12.3
    assert calc.OPS["diff"](800, 960) == 160
    assert calc.OPS["ratio"](5, 100) == 5
    assert calc.OPS["sum"](1, 2, 3) == 6


def test_compute_refuses_mixed_units():
    assert calc.compute("diff", [v(1, "억 원"), v(2, "조 원")]) is None


def test_refusal_when_nothing_extracted():
    answer, refused = calc.make_answer({"yesno": None, "values": [], "op": "none", "quote": ""})
    assert refused and M0_REFUSAL.search(answer)


def test_unit_mismatch_is_a_refusal_m0_can_detect():
    answer, refused = calc.make_answer({"yesno": None, "values": [v(1, "억 원"), v(2, "조 원")], "op": "diff"})
    assert refused and M0_REFUSAL.search(answer)


def test_yesno_with_number_and_sources():
    answer, refused = calc.make_answer(
        {"yesno": "네", "values": [v(5, "일", "이상", src=2)], "op": "none", "quote": "5일 이상 사용하는 공사"}
    )
    assert not refused
    assert answer == "▶ 네 · 5일 이상  [2]"


def test_many_numbers_keep_commas_and_all_sources():
    answer, _ = calc.make_answer(
        {"yesno": None, "values": [v(10, "년", "이하", 1), v(500000000, "원", "이하", 3)], "op": "none"}
    )
    assert answer == "▶ 10년 이하 · 500,000,000원 이하  [1][3]"


def test_terse_off_adds_quote_line():
    ex = {"yesno": "아니요", "values": [], "op": "none", "quote": "  5년마다 실시한다 "}
    assert calc.make_answer(ex, terse=True)[0] == "▶ 아니요"
    assert calc.make_answer(ex, terse=False)[0] == '▶ 아니요\n근거: "5년마다 실시한다"'


def test_growth_shows_inputs():
    answer, _ = calc.make_answer({"yesno": None, "values": [v(100, "억 원", src=1), v(150, "억 원", src=2)], "op": "growth"})
    assert answer.splitlines() == ["▶ 50%  [1][2]", "(100억 원 → 150억 원)"]


def test_chunk_id_shape():
    assert textprep.chunk_id("PUB-D08 소음ㆍ진동.pdf", 23, 1) == "pub08-p23-c1"
    assert textprep.chunk_id("PUB-D08 소음ㆍ진동.pdf", 23, 2, ocr=True) == "pub08-p23-o2"


def test_repeated_header_removed():
    pages = ["찾기쉬운 생활법령정보\n본문 하나\n1", "찾기쉬운 생활법령정보\n본문 둘\n2", "찾기쉬운 생활법령정보\n본문 셋\n3"]
    drop = textprep.repeated_lines(pages)
    assert "찾기쉬운 생활법령정보" in drop
    assert textprep.strip_lines(pages[0], drop) == "본문 하나"


def test_ocr_lines_already_in_pdf_text_are_dropped():
    assert textprep.ocr_new_lines("3,000 만원\n새 줄", "금액은 3000만원 이하") == "새 줄"


def test_rrf_puts_doc_found_by_both_first():
    assert textprep.rrf_fuse([["a", "b"], ["c", "b"]])[0] == "b"
