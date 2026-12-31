"""실손보험 챗봇 (v-insurance-01) 계산기 검사. 규칙은 여기서 만들고, 기대값은 손으로 계산했다."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "v_insurance_01_calc", Path(__file__).resolve().parents[1] / "v-insurance-01" / "calc.py")
calc = importlib.util.module_from_spec(spec)
spec.loader.exec_module(calc)


def rule(**over) -> dict:
    return {"id": "t", "generation": 4, "pay": "비급여", "group": "시험", "keywords": [], "visit": "통원", "covered": True,
            "self_pct": 30, "min_deduct": None, "limit_visit": None, "limit_year": None, "limit_count": None,
            "self_cap_year": None, "note": "", "refs": [], **over}


FLAT = {"의원": 30000, "병원": 30000, "상급종합병원": 30000}
TIER = {"의원": 10000, "병원": 10000, "상급종합병원": 20000}


def only(out: dict) -> tuple[int, int]:
    assert out["ok"] and len(out["cases"]) == 1
    return out["cases"][0]["refund"], out["cases"][0]["self"]


@pytest.mark.parametrize("amount, want", [
    (150000, (105000, 45000)),  # 30% 45,000 > 30,000
    (100000, (70000, 30000)),  # 같음
    (50000, (20000, 30000)),  # 최소 공제가 큼
    (30000, (0, 30000)), (20000, (0, 20000)),  # 공제보다 적게 냄: 낸 만큼만 부담
])
def test_bigger_deduction_is_used(amount, want):
    assert only(calc.refund(rule(min_deduct=FLAT), amount)) == want


def test_deduction_is_taken_every_visit():
    assert only(calc.refund(rule(min_deduct=FLAT), 50000, count=3)) == (60000, 90000)  # 합쳐서 빼면 105,000이라 다름


def test_visit_limit_applies_after_deduction():
    assert only(calc.refund(rule(limit_visit=200000), 250000)) == (175000, 75000)
    assert only(calc.refund(rule(limit_visit=200000), 400000)) == (200000, 200000)


def test_count_then_year_limit():
    r = rule(min_deduct=FLAT, limit_count=50, limit_year=3500000)
    assert only(calc.refund(r, 90000, count=52)) == (3000000, 1680000)  # 60,000 x 50
    assert only(calc.refund(r, 150000, count=40)) == (3500000, 2500000)  # 105,000 x 40 = 4,200,000


def test_paid_this_year_reduces_limit():
    r = rule(min_deduct=FLAT, limit_year=3500000)
    assert only(calc.refund(r, 150000, paid_this_year=3450000)) == (50000, 100000)
    for paid in (3500000, 9000000):
        out = calc.refund(r, 150000, paid_this_year=paid)
        assert only(out) == (0, 150000)
        assert any("이미 다 써서" in s for s in out["cases"][0]["steps"])


def test_inpatient_self_cap_then_year_limit():
    r = rule(visit="입원", self_pct=20, self_cap_year=2000000, limit_year=50000000)
    assert only(calc.refund(r, 5000000)) == (4000000, 1000000)
    assert only(calc.refund(r, 15000000)) == (13000000, 2000000)  # 20%는 3,000,000
    assert only(calc.refund(r, 60000000)) == (50000000, 10000000)  # 넘은 금액도 1년 한도 안에서만
    assert only(calc.refund({**r, "visit": "통원"}, 15000000)) == (12000000, 3000000)  # 통원에는 상한이 없다


def test_hospital_unknown_splits_and_merges():
    r = rule(self_pct=20, min_deduct=TIER)
    got = [(c["hospital"], c["refund"]) for c in calc.refund(r, 30000)["cases"]]
    assert got == [("의원 · 병원", 20000), ("상급종합병원", 10000)]
    out = calc.refund(r, 200000)  # 20%가 어디서나 더 커서 하나
    assert only(out) == (160000, 40000) and out["cases"][0]["hospital"] is None


def test_hospital_known():
    r = rule(self_pct=20, min_deduct=TIER)
    assert only(calc.refund(r, 30000, hospital="의원")) == (20000, 10000)
    out = calc.refund(r, 30000, hospital="종합병원")  # 상급종합병원과 공제금액이 같다
    assert only(out) == (10000, 20000) and out["cases"][0]["hospital"] == "종합병원"
    assert len(calc.refund(r, 30000, hospital="모르는 곳")["cases"]) == 2


def test_fraction_of_won_goes_to_self():
    assert only(calc.refund(rule(), 10001)) == (7000, 3001)  # 3,000.3원 → 3,001원


@pytest.mark.parametrize("over, args", [
    ({"covered": False, "self_pct": None}, {"amount": 10000}), ({"self_pct": None}, {"amount": 10000}),
    ({}, {"amount": 0}), ({}, {"amount": -1}), ({}, {"amount": None}), ({}, {"amount": 1000.5}),
    ({}, {"amount": 10000, "count": 0}), ({}, {"amount": 10000, "paid_this_year": -1}),
])
def test_cannot_calculate_gives_reason(over, args):
    out = calc.refund(rule(**over), **args)
    assert not out["ok"] and out["reason"] and out["cases"] == [] and out["rule_id"] == "t"


def test_zero_pct_is_not_missing():
    assert only(calc.refund(rule(self_pct=0), 10000)) == (10000, 0)


def test_steps_show_the_numbers():
    steps = calc.refund(rule(min_deduct=FLAT), 150000)["cases"][0]["steps"]
    assert "150,000원" in steps[0] and "45,000원" in steps[1] and "105,000원" in steps[-1]


def test_limit_that_depends_on_hospital():
    r = rule(visit="입원", self_pct=50, limit_year=10_000_000, by_hospital={"의원": {"limit_visit": 3_000_000}, "병원": {"limit_visit": 3_000_000}})
    out = calc.refund(r, 8_000_000)
    assert [(c["hospital"], c["refund"]) for c in out["cases"]] == [("의원 · 병원", 3_000_000), ("상급종합병원", 4_000_000)]
    assert only(calc.refund(r, 8_000_000, "종합병원")) == (4_000_000, 4_000_000)
    assert only(calc.refund(r, 4_000_000)) == (2_000_000, 2_000_000)  # 한도 안이면 하나로 합친다


def test_self_cap_only_for_big_hospital():
    r = rule(visit="입원", limit_year=50_000_000, by_hospital={"상급종합병원": {"self_cap_year": 5_000_000}})
    assert only(calc.refund(r, 20_000_000, "종합병원")) == (15_000_000, 5_000_000)  # 30%는 600만, 상한 500만
    assert only(calc.refund(r, 20_000_000, "병원")) == (14_000_000, 6_000_000)


def test_room_is_limited_per_day():
    r = rule(visit="입원", self_pct=50, limit_day=100_000, limit_year=50_000_000)
    assert only(calc.refund(r, 3_000_000, days=3)) == (300_000, 2_700_000)
    assert only(calc.refund(r, 300_000, days=3)) == (150_000, 150_000)
    out = calc.refund(r, 3_000_000)
    assert not out["ok"] and "입원 일수" in out["reason"]
