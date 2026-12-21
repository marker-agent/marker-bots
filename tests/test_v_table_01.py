"""표 봇 문서 색인 (v-table-01) 검사. 키 · DB · PDF 없이 청크 형식 · 글 다듬기 · 표 자르기 · 그림 OCR 글만 본다."""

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


PAGE = (0, 0, 600, 800)  # 쪽 면적 480,000


def test_merge_rects_joins_touching_drawing_parts():
    parts = [(100, 100, 200, 110), (100, 113, 200, 300), (400, 400, 410, 410)]
    assert textprep.merge_rects(parts, gap=5) == [(100, 100, 200, 300), (400, 400, 410, 410)]


def test_pick_figures_drops_icons_backgrounds_and_tables():
    chart = (50, 100, 350, 400)  # 90,000 = 19% → 남김
    icon = (10, 10, 40, 40)  # 0.2% → 로고 · 아이콘
    background = (0, 0, 600, 790)  # 99% → 쪽 배경
    in_table = (50, 500, 350, 700)  # 표와 겹침
    table = (40, 490, 560, 760)
    border = (20, 20, 580, 21)  # 쪽 테두리 선 (가로가 쪽의 93%)
    assert textprep.pick_figures([chart, icon, background, border, in_table], PAGE, [table]) == [chart]


def test_near_text_takes_caption_and_inner_labels_only():
    fig = (100, 200, 400, 400)
    blocks = [
        (100, 170, 400, 190, "<그림 1> 연도별 매출"),  # 위 캡션 (40pt 안)
        (150, 300, 250, 320, "2024"),  # 그림 안 글
        (100, 420, 400, 435, "자료: 통계청"),  # 아래 출처 (40pt 안)
        (100, 600, 400, 620, "멀리 떨어진 본문"),
        (450, 300, 590, 320, "옆 단 글"),  # 좌우로 안 겹침
    ]
    assert textprep.near_text(fig, blocks) == "<그림 1> 연도별 매출\n2024\n자료: 통계청"


def test_text_ratio_tells_text_box_from_chart():
    box = (0, 0, 100, 100)
    assert textprep.text_ratio(box, [(0, 0, 100, 80)]) == 0.8  # ※ 안내 상자: 글이 꽉 참
    assert textprep.text_ratio(box, [(0, 90, 30, 100)]) == 0.03  # 도표: 축 이름표만


def test_figure_content_keeps_only_new_ocr_lines():
    page = "모범업소 표지판\n본문 글 1,000원"
    ocr = textprep.ocr_new_lines("모범업소 표지판\nModel Restaurant\n본문 글 1000원\n ", page)
    assert ocr == "Model Restaurant"
    assert textprep.figure_content("<그림 1>", ocr, 800) == f"<그림 1>\n{textprep.FIG_OCR_MARK}\nModel Restaurant"
    assert textprep.figure_content("<그림 1>", "", 800) == "<그림 1>"
    assert textprep.figure_content("", "7,000억원", 800) == f"{textprep.FIG_OCR_MARK}\n7,000억원"


def test_short_or_symbol_ocr_is_not_attached():
    assert not textprep.ocr_usable("은생활법령", 15, 0.6)
    assert not textprep.ocr_usable("80 / 표", 15, 0.6)
    assert not textprep.ocr_usable("· | + | A+ | × | BOOI | * | ++ | 1록4", 15, 0.6)
    assert textprep.ocr_usable("(0) 2,280,959명 (14%) 238,317명(1%) 2,232,985명(14%)", 15, 0.6)  # 숫자가 대부분인 도표는 둠


def test_ocr_figure_chunk_id_uses_o():
    assert textprep.chunk_id("COM-D01", 12, 3, ocr=True) == "com01-p12-o3"
