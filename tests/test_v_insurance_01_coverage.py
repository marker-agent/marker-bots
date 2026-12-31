"""v-insurance-01 보장 규칙표(coverage.py) 검사. 키 · DB 없이 돈다. 근거 쪽 대조는 문서가 로컬에 있을 때만."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("v_insurance_01_coverage", ROOT / "v-insurance-01" / "coverage.py")
cov = importlib.util.module_from_spec(spec)
spec.loader.exec_module(cov)

KEYS = {"id", "generation", "pay", "group", "keywords", "visit", "covered", "self_pct", "min_deduct", "limit_visit", "limit_day",
        "limit_year", "limit_count", "self_cap_year", "by_hospital", "note", "refs"}
NUMS = ("self_pct", "min_deduct", "limit_visit", "limit_day", "limit_year", "limit_count", "self_cap_year")
DOCS = ROOT / "data" / "hf" / "marker-rag-dec2026-insurance"


def ids(*args, **kw) -> set[str]:
    return {r["id"] for r in cov.lookup(*args, **kw)}


def one(id: str) -> dict:
    return next(r for r in cov.RULES if r["id"] == id)


def test_every_row_has_the_agreed_shape():
    assert len({r["id"] for r in cov.RULES}) == len(cov.RULES)
    for r in cov.RULES:
        assert set(r) == KEYS, r["id"]
        assert r["generation"] in (4, 5) and r["pay"] in ("급여", "비급여") and r["visit"] in (None, *cov.VISITS)
        assert isinstance(r["covered"], bool) and isinstance(r["keywords"], list) and r["group"]
        for k in NUMS:
            assert r[k] is None or (isinstance(r[k], dict) if k == "min_deduct" else type(r[k]) is int), (r["id"], k)
        if r["min_deduct"]:
            assert set(r["min_deduct"]) == {"의원", "병원", "상급종합병원"}
        for tier, nums in (r["by_hospital"] or {}).items():
            assert tier in ("의원", "병원", "상급종합병원") and nums and set(nums) <= {"limit_visit", "self_cap_year"}
        if r["covered"]:
            assert r["limit_year"] and (r["self_pct"] is not None or r["note"])
        else:
            assert r["note"] and all(r[k] is None for k in NUMS)
        assert r["refs"], r["id"]
        for ref in r["refs"]:
            assert set(ref) == {"source", "page", "clause_no", "clause_title"} and ref["page"] >= 1 and ref["source"].endswith(".pdf")


@pytest.mark.parametrize("id, pct, deduct, visit, year, count, cap", [
    ("g4-pay-inpatient", 20, None, None, 50_000_000, None, 2_000_000),
    ("g4-pay-outpatient", 20, (10_000, 20_000), 200_000, 50_000_000, None, None),
    ("g4-nonpay-inpatient", 30, None, None, 50_000_000, None, None),
    ("g4-nonpay-outpatient", 30, (30_000, 30_000), 200_000, 50_000_000, 100, None),
    ("g4-nonpay-physio", 30, (30_000, 30_000), None, 3_500_000, 50, None),
    ("g4-nonpay-injection", 30, (30_000, 30_000), None, 2_500_000, 50, None),
    ("g4-nonpay-mri", 30, (30_000, 30_000), None, 3_000_000, None, None),
    ("g5-pay-inpatient", 20, None, None, 50_000_000, None, 2_000_000),
    ("g5-pay-outpatient", None, (10_000, 20_000), 200_000, 50_000_000, None, None),
    ("g5-severe-inpatient", 30, None, None, 50_000_000, None, None),
    ("g5-severe-physio", 30, (30_000, 30_000), None, 3_500_000, 50, None),
    ("g5-nonsevere-inpatient", 50, None, None, 10_000_000, None, None),
    ("g5-nonsevere-outpatient", 50, (50_000, 50_000), 200_000, 10_000_000, 100, None),
    ("g5-nonsevere-mri", 50, (50_000, 50_000), None, 2_000_000, None, None),
])
def test_key_numbers(id, pct, deduct, visit, year, count, cap):
    r = one(id)
    got = r["min_deduct"] and (r["min_deduct"]["의원"], r["min_deduct"]["상급종합병원"])
    assert (r["self_pct"], got, r["limit_visit"], r["limit_year"], r["limit_count"], r["self_cap_year"]) == (pct, deduct, visit, year, count, cap)


def test_lookup_picks_the_special_rule():
    assert ids(4, "도수치료", "통원") == {"g4-nonpay-physio"}
    assert ids(4, "도수 치료", "입원") == {"g4-nonpay-physio"}
    assert ids(4, "무릎 MRI", "통원", "비급여") == {"g4-nonpay-mri"}
    assert ids(4, "비타민 주사", "통원", "비급여") == {"g4-no-vitamin"}
    assert ids(4, "라식") == {"g4-no-vision"}


def test_fifth_generation_physio_is_covered_only_when_severe():
    rows = {r["id"]: r["covered"] for r in cov.lookup(5, "도수치료", "통원")}
    assert rows == {"g5-severe-physio": True, "g5-no-nonsevere-physio": False}


def test_unknown_pay_returns_both_sides():
    assert ids(4, "MRI", "통원") == {"g4-pay-outpatient", "g4-nonpay-mri"}
    assert ids(4, "치질", "입원") == {"g4-pay-inpatient", "g4-no-anal"}
    assert ids(4, None, "통원", "급여") == {"g4-pay-outpatient"}


def test_general_rule_when_nothing_special():
    assert ids(4, "맹장 수술", "입원", "비급여") == {"g4-nonpay-inpatient"}
    assert ids(5, "맹장 수술", "입원", "비급여") == {"g5-severe-inpatient", "g5-nonsevere-inpatient"}
    assert ids(4, "항암 주사", "통원", "비급여") == {"g4-nonpay-outpatient"}  # 주사료 한도가 아니다
    assert ids(4, "체외충격파 쇄석술", "입원", "급여") == {"g4-pay-inpatient"}
    assert ids(3, "도수치료") == set()


def test_birth_differs_by_generation():
    assert [r["covered"] for r in cov.lookup(4, "제왕절개", "입원", "급여")] == [False]
    row = cov.lookup(5, "제왕절개", "입원", "급여")[0]
    assert row["covered"] and "280일" in row["note"]


def test_lookup_result_can_be_changed_safely():
    cov.lookup(4, "도수치료")[0]["refs"].clear()
    assert cov.lookup(4, "도수치료")[0]["refs"]


@pytest.mark.parametrize("name, want", [
    ("도수치료", "비급여"), ("체외충격파", "비급여"), ("비급여 MRI", "비급여"), ("급여 주사", "급여"), ("예방접종", "비급여"),
    ("MRI", None), ("주사", None), ("체외충격파 쇄석술", None), ("항암 주사", None), ("충치", None), (None, None), ("", None),
])
def test_pay_of(name, want):
    assert cov.pay_of(name) == want


# ── 근거 쪽에 그 말이 정말 있는지 ──
WORDS = {
    "g4-pay-inpatient": ["의80%에해당하는금액", "연간200만원을초과", "5천만원이내"],
    "g4-pay-outpatient": ["1만원과보장대상의료비의20%", "2만원과보장대상의료비의20%", "통원1회당20만원이내"],
    "g4-nonpay-inpatient": ["의70%에해당하는금액", "5천만원이내"],
    "g4-nonpay-room": ["비급여병실료의50%", "10만원을한도"],
    "g4-nonpay-outpatient": ["3만원과보장대상의료비의30%", "통원100회", "통원1회당20만원이내"],
    "g4-nonpay-physio": ["350만원이내에서50회", "최초10회"],
    "g4-nonpay-injection": ["250만원이내에서50회", "항암제,항생제"],
    "g4-nonpay-mri": ["300만원이내에서보상"],
    "g5-pay-inpatient": ["의80%에해당하는금액", "연간200만원을초과"],
    "g5-pay-outpatient": ["1만원,보장대상의료비의20%", "2만원,보장대상의료비의20%", "건강보험본인부담률은", "통원1회당20만원이내"],
    "g5-pay-birth-inpatient": ["분만예정일로부터280일"],
    "g5-pay-fertility-inpatient": ["2년이내"],
    "g5-severe-inpatient": ["의70%에해당하는금액", "연간500만원을초과", "5천만원이내"],
    "g5-severe-outpatient": ["3만원과보장대상의료비의30%", "통원100회"],
    "g5-severe-physio": ["350만원이내에서50회"],
    "g5-severe-injection": ["250만원이내에서50회"],
    "g5-severe-mri": ["300만원이내에서보상"],
    "g5-nonsevere-inpatient": ["의50%에해당하는금액", "1회당300만원을한도", "1천만원이내"],
    "g5-nonsevere-outpatient": ["5만원과보장대상의료비의50%", "통원100일", "통원1일당20만원이내"],
    "g5-nonsevere-mri": ["5만원과보장대상의료비의50%", "200만원이내에서보상"],
    "g5-no-nonsevere-physio": ["근골격계이학요법치료치료행위에수반된일체의의료비", "체외충격파치료행위에수반된일체의의료비"],
    "g5-no-nonsevere-injection": ["희귀의약품을제외한주사치료"],
}
for _g in (4, 5):
    WORDS |= {f"g{_g}-no-{k}": v for k, v in {
        "dental": ["치과치료"], "korean": ["한방치료"], "vitamin": ["영양제"], "supplies": ["안경"], "care": ["간병비"], "obesity": ["비만(E66"],
        "anal": ["직장또는항문"], "mental": ["정신및행동장애"], "birth": ["임신,출산"], "fertility": ["보조생식술", "습관성유산"], "incontinence": ["요실금"],
        "skin": ["탈모", "사마귀"], "cosmetic": ["미용목적"], "vision": ["시력교정술"], "checkup": ["건강검진"], "vaccine": ["예방접종"],
        "abroad": ["외국에있는"], "pay-incontinence": ["요실금"]}.items()}
WORDS |= {
    "g4-pay-fertility-inpatient": ["습관성유산", "2년이내"], "g4-no-pay-birth": ["임신,출산"],
    "g5-severe-room": ["비급여병실료의50%", "10만원을한도"], "g5-nonsevere-room": ["비급여병실료의50%", "10만원을한도"],
}


def test_every_rule_is_checked_against_the_document():
    """약 처방 줄은 통원 줄과, 전용 급여의 통원 줄은 입원 줄과 근거가 같다."""
    for r in cov.RULES:
        twin = r["id"].replace("-pharmacy", "-outpatient")
        assert {twin, twin.replace("-outpatient", "-inpatient")} & set(WORDS), r["id"]


@pytest.fixture(scope="module")
def page_text():
    fitz = pytest.importorskip("pymupdf")
    found = {p.relative_to(DOCS).as_posix().removeprefix("pdfs/"): p for p in DOCS.rglob("*.pdf")}
    names = {ref["source"] for r in cov.RULES for ref in r["refs"]}
    if not names <= set(found):
        pytest.skip("약관 PDF가 로컬에 없음")
    opened = {n: fitz.open(found[n]) for n in names}
    cache: dict = {}

    def read(source: str, page: int) -> str:
        if (source, page) not in cache:
            cache[source, page] = re.sub(r"\s+", "", opened[source][page - 1].get_text()).replace("‧", "·")
        return cache[source, page]

    return read


@pytest.mark.skipif(not DOCS.exists(), reason="약관 문서가 로컬에 없음")
def test_words_are_on_the_cited_pages(page_text):
    missing = []
    for id, words in WORDS.items():
        pages = [page_text(ref["source"], ref["page"]) for ref in one(id)["refs"]]
        missing += [(id, w) for w in words if not any(w in p for p in pages)]
        if not one(id)["covered"]:  # 면책은 적어 둔 쪽마다 그 말이 있어야 한다
            missing += [(id, ref["page"]) for ref, p in zip(one(id)["refs"], pages) if not any(w in p for w in words)]
    assert not missing


def test_numbers_that_depend_on_hospital():
    assert one("g5-severe-inpatient")["by_hospital"] == {"상급종합병원": {"self_cap_year": 5_000_000}}
    assert one("g5-nonsevere-inpatient")["by_hospital"] == {"의원": {"limit_visit": 3_000_000}, "병원": {"limit_visit": 3_000_000}}


def test_short_words_do_not_match_inside_other_words():
    assert ids(4, "무릎의 치료", "통원", "비급여") == ids(4, "두통에 대한 약", "통원", "비급여") == {"g4-nonpay-outpatient"}
    assert ids(4, "의치", pay="비급여") == {"g4-no-dental"} and ids(4, "보약 한약", pay="비급여") == {"g4-no-korean"}
    assert ids(4, "자연분만", pay="급여") == {"g4-no-pay-birth"}


def test_severe_picks_one_side():
    assert ids(5, "도수치료", severe=True) == {"g5-severe-physio"} and ids(5, "도수치료", severe=False) == {"g5-no-nonsevere-physio"}
    assert cov.by_severe("도수치료") and cov.by_severe("폐렴 치료") and not cov.by_severe("임플란트")
    assert cov.per_day("1인실") and not cov.per_day("도수치료")


@pytest.mark.skipif(not DOCS.exists(), reason="약관 문서가 로컬에 없음")
def test_source_is_the_file_name_in_documents_csv():
    import csv

    with open(DOCS / "documents.csv", encoding="utf-8-sig") as f:
        names = {row["file_name"] for row in csv.DictReader(f)}
    assert {ref["source"] for r in cov.RULES for ref in r["refs"]} <= names


def test_room_fee_by_other_names():
    """12/30 실제 LLM이 1인실 병실료를 "병실료"라고만 뽑아 일반 입원 규칙(70%)으로 계산했다."""
    for name in ("병실료", "1인실 병실료", "특실 입원", "2인실"):
        assert ids(4, name, "입원", "비급여") == {"g4-nonpay-room"} and cov.per_day(name), name
    assert cov.pay_of("1인실") == "비급여" and cov.pay_of("병실료") is None
    assert ids(4, "병실료", "입원", "급여") == {"g4-pay-inpatient"}


def test_by_visit():
    assert not cov.by_visit("체외충격파") and not cov.by_visit("주사", "비급여") and not cov.by_visit("MRI", "비급여")
    assert cov.by_visit("주사") and cov.by_visit("위내시경", "비급여") and cov.by_visit("진료비", "급여")
