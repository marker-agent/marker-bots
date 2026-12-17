"""커머스 문서 색인 (v-table-01용) 검사. 키 · DB · PDF 없이 청크 형식 · 글 다듬기 · 표 자르기만 본다."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

BOT = Path(__file__).resolve().parents[1] / "v-table-01"
spec = importlib.util.spec_from_file_location("v_table_01_textprep", BOT / "textprep.py")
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


def test_clean_table_drops_dot_leaders_and_placeholders():
    md = "|음식점 운영 . . . . . . 1|Col2|\n|---|---|\n|목차<br> .<br> .<br> .|3|\n|1.5 kg<br><br> <br>2.0|a<br> <br>|"
    assert textprep.clean_table(md) == "|음식점 운영 1||\n|---|---|\n|목차|3|\n|1.5 kg<br>2.0|a|"


def test_split_table_keeps_rows_whole_and_repeats_header():
    rows = [f"|유형 {i}|해결 기준 {i}|" for i in range(30)]
    md = "\n".join(["|분쟁 유형|해결 기준|", "|---|---|", *rows])
    parts = textprep.split_table(md, 120)
    assert len(parts) > 1
    for part in parts:
        lines = part.splitlines()
        assert lines[:2] == ["|분쟁 유형|해결 기준|", "|---|---|"] and len(part) <= 120
    assert [r for p in parts for r in p.splitlines()[2:]] == rows  # 행을 빠짐없이 순서대로, 자르지 않고


def test_split_table_long_title_moves_above_table_and_keeps_empty_header():
    title_row = "|" + "식료품 " * 20 + "|<br>|"
    rows = [f"|항목 {i}|{i}|" for i in range(20)]
    md = "\n".join([title_row, "|---|---|", *rows])
    parts = textprep.split_table(md, 120)
    title = ("식료품 " * 20).strip()
    assert len(parts) > 1 and parts[0].splitlines()[0] == title  # 제목은 첫 조각의 표 위 글 줄
    for i, part in enumerate(parts):
        lines = part.splitlines()[1:] if i == 0 else part.splitlines()
        assert lines[:2] == ["| | |", "|---|---|"]  # 모든 조각이 머리 행 + 구분선으로 시작 (마크다운 표)
        assert title not in "\n".join(lines)
    body = [r for i, p in enumerate(parts) for r in p.splitlines()[(3 if i == 0 else 2):]]
    assert body == rows


def test_small_table_is_one_piece():
    md = "|a|b|\n|---|---|\n|1|2|"
    assert textprep.split_table(md, 800) == [md]
