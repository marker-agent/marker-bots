"""표 봇 (v-table-01) 검사. 키 · DB · PDF 없이 청크 형식 · 글 다듬기 · 표 자르기 · 근거 고르기 · 표 모드 · 거절 · 그래프 모양만 본다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-table-01"


SHARED = ("config", "textprep", "answer", "prep", "retrieval")  # 봇마다 같은 이름의 모듈 (다른 봇 테스트와 안 섞이게 지움)


def forget_shared() -> None:
    for name in SHARED:
        sys.modules.pop(name, None)


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_table_01_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # LangGraph가 State 타입 힌트를 읽을 때 필요
    spec.loader.exec_module(mod)
    return mod


textprep = load("textprep")
sys.path.insert(0, str(BOT))  # prep.py가 textprep을 불러옴
try:
    prep = load("prep")
finally:
    sys.path.remove(str(BOT))
    forget_shared()
answer = load("answer")

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")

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


# ── 답하는 봇 ──
def hit(kind: str, text: str = "글") -> dict:
    return {"chunk_type": kind, "text": text}


def test_put_first_moves_picked_chunk_to_1():
    hits = [hit("문단", "a"), hit("표", "b"), hit("그림", "c")]
    assert [h["text"] for h in prep.put_first(hits, "3")] == ["c", "a", "b"]
    assert [h["text"] for h in prep.put_first(hits, "1")] == ["a", "b", "c"]
    for pick in (prep.NONE, "9", "0", "x"):
        assert prep.put_first(hits, pick) == hits
    assert prep.choices(3) == ["1", "2", "3", "없음"]


TABLE = "별표 2 동물사료\n|분쟁 유형|해결 기준|\n|---|---|\n|부패<br>변질|교환|\n|수량 부족|환급|"


def test_table_modes():
    assert prep.transform_table(TABLE, "keep") == TABLE
    assert prep.transform_table(TABLE, "flatten") == "별표 2 동물사료\n분쟁 유형 해결 기준 부패 변질 교환 수량 부족 환급"
    assert prep.transform_table(TABLE, "column") == "별표 2 동물사료\n분쟁 유형 부패 변질 수량 부족 해결 기준 교환 환급"
    with pytest.raises(ValueError):
        prep.transform_table(TABLE, "shuffle")


def test_shift_mode_moves_values_down_one_row_and_keeps_table_shape():
    t = "별표\n|품목|보증|보유|\n|---|---|---|\n|세탁기|1년|7년|\n|냉장고|1년|9년|\n|노트북|2년|4년|"
    assert prep.transform_table(t, "shift") == ("별표\n| 품목 | 보증 | 보유 |\n|---|---|---|\n| 세탁기 | 2년 | 4년 |\n"
                                                "| 냉장고 | 1년 | 7년 |\n| 노트북 | 1년 | 9년 |")
    assert prep.transform_table(TABLE, "shift") != TABLE
    one_row = "|a|b|\n|---|---|\n|1|2|"
    assert prep.transform_table(one_row, "shift") == one_row  # 값 행이 하나면 밀 수 없음


def test_corrupt_rate_is_fixed_per_chunk_and_close_to_rate():
    ids = [f"com01-p{i}-c1" for i in range(1000)]
    assert all(prep.corrupt(i, 1.0) for i in ids) and not any(prep.corrupt(i, 0.0) for i in ids)
    assert 650 < sum(prep.corrupt(i, 0.7) for i in ids) < 750
    assert [prep.corrupt(i, 0.7) for i in ids] == [prep.corrupt(i, 0.7) for i in ids]  # 늘 같은 결과
    hits = [{"chunk_id": "x", "chunk_type": "표", "text": TABLE}, {"chunk_id": "y", "chunk_type": "문단", "text": "글"}]
    assert prep.prepare(hits, "flatten", "garble", rate=0.0) == f"[1] (표) {TABLE}\n\n[2] (문단) 글"  # 0이면 안 망가뜨림
    assert not prep.broken(hits[1], "flatten", "garble") and not prep.broken(hits[0], "keep", "garble")


FIG = f"<그림 1> 모범업소 표지판\n{textprep.FIG_OCR_MARK}\nModel Restaurant"


def test_prepare_numbers_by_rank_and_changes_only_tables_and_figures():
    hits = [hit("문단", "|a|b|"), hit("표", "|a|b|\n|---|---|\n|1|2|"), hit("그림", FIG)]
    assert prep.prepare(hits, "flatten", "caption") == \
        "[1] (문단) |a|b|\n\n[2] (표) a b 1 2\n\n[3] (그림) <그림 1> 모범업소 표지판"
    assert prep.prepare(hits[2:], "flatten", "ocr") == f"[1] (그림) {FIG}"


def test_figure_caption_mode_drops_ocr_text():
    assert prep.transform_figure(FIG, "caption") == "<그림 1> 모범업소 표지판"
    assert prep.transform_figure(f"{textprep.FIG_OCR_MARK}\n7,000억원", "caption") == "(그림 주변 글 없음)"
    assert prep.transform_figure("캡션만", "caption") == "캡션만"
    with pytest.raises(ValueError):
        prep.transform_figure(FIG, "vlm")


def test_figure_garble_mode_shifts_numbers_but_keeps_text():
    fig = f"<그림> 정책자금\n{textprep.FIG_OCR_MARK}\n2026년\n일반 자금 | 1,200 | 6쪽\n전용 자금 | 7,000 | 10쪽\n재해 자금 | 1,000 | 8쪽"
    out = prep.transform_figure(fig, "garble")  # 1,200 · 7,000 · 1,000끼리, 6 · 8끼리, 혼자인 10은 끝자리를 헷갈림, 연도는 그대로
    assert out == f"<그림> 정책자금\n{textprep.FIG_OCR_MARK}\n2026년\n일반 자금 | 1,000 | 8쪽\n전용 자금 | 1,200 | 18쪽\n재해 자금 | 7,000 | 6쪽"
    assert prep.garble_ocr("바닥에서 15cm 이상") == "바닥에서 16cm 이상"
    assert prep.transform_figure(fig, "garble") == out  # 늘 같은 결과
    assert prep.garble_ocr("가\n나\n다") == "다\n가\n나"  # 숫자가 없으면 줄 순서를 민다
    assert prep.garble_ocr("시행 2025-11-04 · 2025.11.04 · 3월 15일 · 2020") == "시행 2025-11-04 · 2025.11.04 · 3월 15일 · 2020"  # 날짜는 그대로
    assert prep.garble_ocr("2026년 기준 15명") == "2026년 기준 16명"
    assert prep.transform_figure("캡션만", "garble") == "캡션만"


def test_figure_content_keeps_only_new_ocr_lines():
    page = "모범업소 표지판\n본문 글 1,000원"
    ocr = textprep.ocr_new_lines("모범업소 표지판\nModel Restaurant\n본문 글 1000원\n ", page)
    assert ocr == "Model Restaurant"
    assert textprep.figure_content("<그림 1>", ocr, 800) == (f"<그림 1>\n{textprep.FIG_OCR_MARK}\nModel Restaurant", True)
    assert textprep.figure_content("<그림 1>", "", 800) == ("<그림 1>", False)
    assert textprep.figure_content("", "7,000억원", 800) == (f"{textprep.FIG_OCR_MARK}\n7,000억원", True)


def test_long_near_text_does_not_leave_empty_ocr_mark():
    text, has_ocr = textprep.figure_content("가" * 900, "7,000억원", 800)  # 주변 글이 자리를 다 씀 → OCR 없이 c
    assert text == "가" * 800 and not has_ocr and textprep.FIG_OCR_MARK not in text
    text, has_ocr = textprep.figure_content("가" * 780, "7,000억원 그림", 800)  # 남은 자리만큼만 OCR
    room = 800 - (780 + len(textprep.FIG_OCR_MARK) + 2)
    assert has_ocr and len(text) == 800 and text.endswith(f"{textprep.FIG_OCR_MARK}\n" + "7,000억원 그림"[:room])


def test_short_or_symbol_ocr_is_not_attached():
    assert not textprep.ocr_usable("은생활법령", 15, 0.6)
    assert not textprep.ocr_usable("80 / 표", 15, 0.6)
    assert not textprep.ocr_usable("· | + | A+ | × | BOOI | * | ++ | 1록4", 15, 0.6)
    assert textprep.ocr_usable("(0) 2,280,959명 (14%) 238,317명(1%) 2,232,985명(14%)", 15, 0.6)  # 숫자가 대부분인 도표는 둠


def test_ocr_figure_chunk_id_uses_o():
    assert textprep.chunk_id("COM-D01", 12, 3, ocr=True) == "com01-p12-o3"


def test_not_found_is_a_refusal_m0_can_detect():
    text, cites = answer.format_answer({"status": "not_found", "text": "아마 될 거예요[2]"}, {2})
    assert text == answer.NOT_FOUND and cites == [] and M0_REFUSAL.search(text)


YN_Q = "서빙만 하는 직원도 건강진단을 받아야 하나요?"


def test_yesno_conclusion_is_put_first_by_code():
    assert answer.format_answer({"status": "answer", "yesno": "네", "text": "조리를 안 해도 받아야 해요[1]."}, {1}, YN_Q)[0] == \
        "네, 조리를 안 해도 받아야 해요[1]."
    assert answer.format_answer({"status": "answer", "yesno": "아니요", "text": "아니요, 매년 받아요[2]."}, {2}, YN_Q)[0] == "아니요, 매년 받아요[2]."
    assert answer.format_answer({"status": "answer", "yesno": "해당 없음", "text": "받아야 해요[1]."}, {1}, YN_Q)[0] == "받아야 해요[1]."
    assert answer.format_answer({"status": "not_found", "yesno": "네", "text": ""}, set(), YN_Q)[0] == answer.NOT_FOUND


def test_yesno_only_for_yesno_questions():
    assert answer.is_yesno_question(YN_Q) and answer.is_yesno_question("식당 안에 흡연실을 만들 수 있나요?")
    assert not answer.is_yesno_question("위생교육은 몇 시간 받아야 하나요?")
    assert not answer.is_yesno_question("어떤 업종으로 신고해요?")
    assert answer.format_answer({"status": "answer", "yesno": "네", "text": "6시간이에요[1]."}, {1}, "몇 시간 받아야 하나요?")[0] == \
        "6시간이에요[1]."


def test_unknown_cites_are_dropped():
    text, cites = answer.format_answer({"status": "answer", "text": "일반음식점이에요[1][7]."}, {1, 2, 3, 4, 5})
    assert text == "일반음식점이에요[1]." and cites == [1]
    assert answer.format_answer({"status": "answer", "text": "15일 이내예요[1, 2, 9]."}, {1, 2}) == ("15일 이내예요[1][2].", [1, 2])


def test_graph_shape():
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    sys.path.insert(0, str(BOT))
    try:
        bot = load("bot")
    finally:
        sys.path.remove(str(BOT))
        forget_shared()
    edges = {(e.source, e.target) for e in bot.app.get_graph().edges}
    assert edges == {("__start__", "retrieve"), ("retrieve", "select"), ("select", "generate"), ("generate", "__end__")}
