"""커머스 봇 (v-commerce-01) 검사. 키 · DB 없이 청크 형식 · 글 다듬기 · 답 정리만 본다."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

BOT = Path(__file__).resolve().parents[1] / "v-commerce-01"
spec = importlib.util.spec_from_file_location("v_commerce_01_textprep", BOT / "textprep.py")
textprep = importlib.util.module_from_spec(spec)
spec.loader.exec_module(textprep)

# 팀 청크 형식 (AGENTS.md "조각 형식"): <문서>-p<쪽>-c<순서>
CHUNK_ID = re.compile(r"^[a-z]+\d{2}-p\d+-c\d+$")


def test_chunk_id_follows_team_format():
    cid = textprep.chunk_id("COM-D15", 23, 1)
    assert cid == "com15-p23-c1" and CHUNK_ID.match(cid)


def test_short_doc_keeps_lines_seen_on_two_pages():
    pages = ["가전\n◦ 제조일로부터 5년", "컴퓨터\n◦ 제조일로부터 5년", "기타"]
    assert textprep.repeated_lines(pages) == set()


def test_long_doc_drops_header_lines():
    pages = [f"머리말\n본문 {i}" for i in range(10)]
    assert textprep.repeated_lines(pages) == {"머리말"}
    assert textprep.strip_lines("머리말\n본문 1\n- 3 -", {"머리말"}) == "본문 1"


def test_exclude_pages():
    assert textprep.exclude_pages("49-51, 3") == {3, 49, 50, 51} and textprep.exclude_pages("") == set()


spec_a = importlib.util.spec_from_file_location("v_commerce_01_answer", BOT / "answer.py")
answer = importlib.util.module_from_spec(spec_a)
spec_a.loader.exec_module(answer)

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


def test_unknown_cites_dropped():
    text, cites = answer.format_answer("구입가를 환급해요[2][7]. 교환도 돼요[1].", {1, 2, 3, 4, 5})
    assert text == "구입가를 환급해요[2]. 교환도 돼요[1]." and cites == [1, 2]


def test_not_found_and_empty_are_refusals_m0_can_detect():
    for raw in ["찾을 수 없음", "", "<think>음…</think>"]:
        text, cites = answer.format_answer(raw, {1})
        assert text == answer.NOT_FOUND and cites == [] and M0_REFUSAL.search(text)
