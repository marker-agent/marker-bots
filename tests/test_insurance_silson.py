"""실손 약관 조각 (insurance/chunk_silson.py · index_silson.py) 규칙 테스트. PDF · DB 없이."""

import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "insurance"))
sys.path.insert(0, str(ROOT / "v-table-01"))

import chunk_silson as cs  # noqa: E402
import index_silson as ix  # noqa: E402


def test_clause_title_with_nested_parens():
    m = cs.ART_A.match("제29조 (보험료의 납입을 연체하여 해지된 계약의 부활(효력회복))")
    assert m and m.group(1) == "29" and m.group(3).endswith("(효력회복)")


@pytest.mark.parametrize("line", [
    "제2조(용어의 정의) 이 약관에서 사용하는 용어의 뜻은 <붙임1>과 같습니다.",
    "제40조(관할법원) 이 계약에 관한 소송 및 민사조정은",
    "제1조(보장종목) ① 회사가 판매하는",
])
def test_inline_heading(line):
    assert cs.ART_A_INLINE.match(line)


@pytest.mark.parametrize("line", [
    "제18조(상해보험 계약후 알릴 의무) 제4항 또는 제5항에 따라 보험금을 지급합니다.",
    "제3조(보장종목별 보상내용) 및 제4조(보상하지 않는 사항)에 따라 보상합니다.",
    "제3조(보장종목별 보상내용)에 의한 급여의료비를",
])
def test_citation_is_not_heading(line):
    assert not cs.ART_A.match(line) and not cs.ART_A_INLINE.match(line)


def test_side_tabs_dropped_but_short_words_kept():
    stream = [("text", "보"), ("text", "통"), ("text", "약"), ("text", "관"), ("text", "본문"), ("text", "경우")]
    assert cs.drop_side_tabs(stream) == [("text", "본문"), ("text", "경우")]


def test_page_number_offset():
    pages = [[(0, "text", f"본문\n{p}")] for p in range(1, 11)]
    pages[4].append((1, "text", "55"))  # 표 안 지급률
    off = cs.page_offsets(pages)
    assert off == {0} and 5 - 55 not in off


def test_meta_drops_none():
    assert cs.meta_of(company="표준", sale_start=None, effective_date="2027-01-01") == {
        "company": "표준", "effective_date": "2027-01-01"}


def test_insert_needs_all_docs():
    rows = [{"id": f"ins{d[0][5:]}-p1-c1"} for d in cs.DOCS]
    ix.check_docs(rows)
    with pytest.raises(ValueError, match="빠진 문서"):
        ix.check_docs(rows[:1])


def test_db_heading_with_nested_parens():
    m = cs.ART_B.match("32. (보험료의 납입연체로 인한 해지계약의 부활(효력회복))")
    assert m and m.group(1) == "32" and cs.ART_B.match("5-1. (보험가입금액 한도 등)")
