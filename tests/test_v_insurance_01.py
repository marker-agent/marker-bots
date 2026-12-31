"""실손보험 챗봇 (v-insurance-01) 검사. 키 · 라이브러리 없이 코드로 정하는 부분(rules.py)만 본다."""

from __future__ import annotations

import importlib.util
import re
from datetime import date
from pathlib import Path

import pytest

spec = importlib.util.spec_from_file_location(
    "v_insurance_01_rules", Path(__file__).resolve().parents[1] / "v-insurance-01" / "rules.py")
rules = importlib.util.module_from_spec(spec)
spec.loader.exec_module(rules)

TODAY = date(2026, 12, 29)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


def nonpay(name: str) -> str:
    """coverage.pay_of 대신: 이름만으로 비급여인 치료"""
    return "비급여"


def first(**new) -> dict:
    return rules.merge({}, {"kinds": ["amount"], **new}, "new", False)


@pytest.mark.parametrize("year, month, day, want", [
    (2009, 9, None, [1]), (2009, 10, None, [2]), (2017, 3, None, [2]), (2017, 4, None, [3]),
    (2021, 6, None, [3]), (2022, 3, None, [4]), (2026, 4, None, [4]),
    (2026, 5, None, [4, 5]), (2026, 5, 5, [4]), (2026, 5, 6, [5]), (2026, 6, None, [5]),
    (2021, None, None, [3, 4, 5]),  # 달을 모르면 갈린다
    (2021, 8, None, [4, 5]),  # 5년이 지나 5세대로 재가입됐을 수 있다
    (2022, None, None, [4]), (2022, 13, None, []), (2027, 1, None, []), (None, None, None, []),
])
def test_generation_from_join_date(year, month, day, want):
    assert rules.generations({"join_year": year, "join_month": month, "join_day": day}, TODAY) == want


def test_generation_follows_switch():
    old = {"join_year": 2015, "join_month": 3}
    assert rules.generations(old, TODAY) == [2]
    assert rules.generations({**old, "switched": True, "switch_year": 2023}, TODAY) == [4]
    assert rules.generations({**old, "switched": True}, TODAY) == [3, 4, 5]  # 언제 바꿨는지 모름
    assert rules.generations({"join_year": 2021, "join_month": 8, "switched": False}, TODAY) == [4]
    assert rules.generations({"join_year": 2021, "join_month": 8, "switched": True}, TODAY) == [5]


def test_asks_only_what_is_missing_at_once():
    plan = rules.decide(first(items=[{"name": "도수치료", "amount": None}]), 0, TODAY)
    assert plan["step"] == "ask" and plan["missing"] == ["generation", "visit", "pay", "amount"]
    assert "어떤 치료" not in plan["text"]


def test_reply_fills_slots_and_goes():
    s = first(items=[{"name": "도수치료", "amount": None}])
    s = rules.merge(s, {"kinds": ["coverage"], "join_year": 2022, "join_month": 3, "visit": "통원",
                        "items": [{"name": None, "amount": 150000}]}, "reply", True)
    assert s["kinds"] == ["amount"] and s["items"] == [{"name": "도수치료", "amount": 150000, "count": None}]
    plan = rules.decide(s, 1, TODAY, nonpay)
    assert plan == {"step": "go", "cases": [{"generation": 4, "visit": "통원", "pay": None}], "missing": []}


def test_stops_asking_after_max_and_splits_cases():
    s = first(items=[{"name": "도수치료", "amount": None}])
    assert rules.decide(s, rules.MAX_ASK - 1, TODAY)["step"] == "ask"
    plan = rules.decide(s, rules.MAX_ASK, TODAY)
    assert plan["step"] == "go" and len(plan["cases"]) == rules.MAX_CASES


def test_does_not_ask_again_when_user_does_not_know():
    s = rules.merge(first(items=[{"name": "MRI", "amount": 1}], visit="통원"), {"unknown": ["join_date"]}, "reply", True)
    assert rules.decide(s, 1, TODAY, nonpay)["cases"] == [{"generation": g, "visit": "통원", "pay": None} for g in (4, 5)]
    s = rules.merge(first(), {"no_more": True}, "reply", True)
    assert rules.decide(s, 1, TODAY)["step"] == "go"


def test_unsupported_generation_is_told_without_asking():
    plan = rules.decide(first(join_year=2015, join_month=1), 0, TODAY)
    assert plan["step"] == "unsupported" and "2세대" in plan["text"] and M0_REFUSAL.search(plan["text"])


def test_claim_question_needs_nothing():
    assert rules.decide(rules.merge({}, {"kinds": ["claim"]}, "new", False), 0, TODAY)["step"] == "go"


def test_out_of_scope_replies_differ_and_are_refusals():
    texts = {k: rules.decide(rules.merge({}, {"kinds": [k]}, "new", False), 0, TODAY)["text"] for k in rules.OUT_REPLY}
    assert len(set(texts.values())) == len(texts)
    assert all(M0_REFUSAL.search(t) for k, t in texts.items() if k != "greeting")


def test_mixed_question_keeps_the_answerable_part():
    s = rules.merge({}, {"kinds": ["claim", "premium", "greeting"]}, "new", False)
    assert rules.decide(s, 0, TODAY)["step"] == "go"
    assert rules.split_kinds(s["kinds"]) == (["claim"], ["premium"])


def test_new_question_keeps_join_date_but_drops_treatment():
    s = first(join_year=2022, join_month=3, visit="통원", items=[{"name": "도수치료", "amount": 150000}])
    s = rules.merge(s, {"kinds": ["coverage"]}, "new", False)
    assert s["join_year"] == 2022 and s["visit"] is None and s["items"] == []


def test_string_none_is_empty():
    s = first(join_year="None", company="null", items=[{"name": "도수치료", "amount": "None"}])
    assert s["join_year"] is None and s["company"] is None and s["items"][0]["amount"] is None


def test_changed_join_year_drops_old_month():
    s = rules.merge(first(join_year=2021, join_month=8), {"join_year": 2023}, "reply", True)
    assert (s["join_year"], s["join_month"]) == (2023, None)


def test_renewal_question_and_answer():
    s = first(join_year=2021, join_month=8, visit="통원", items=[{"name": "도수치료", "amount": 150000}])
    plan = rules.decide(s, 0, TODAY, nonpay)
    assert plan["missing"] == ["generation"] and "5세대로 바뀌었나요" in plan["text"]
    s = rules.merge(s, {"generation": 4}, "reply", True)
    assert rules.decide(s, 1, TODAY, nonpay)["cases"] == [{"generation": 4, "visit": "통원", "pay": None}]


# ── 급여 / 비급여 · 횟수 ──
def test_asks_pay_only_when_name_does_not_tell():
    s = first(join_year=2022, join_month=3, visit="통원", items=[{"name": "MRI", "amount": 400000}])
    plan = rules.decide(s, 0, TODAY)
    assert plan["missing"] == ["pay"] and "급여(건강보험 적용)" in plan["text"]
    assert rules.decide(s, 0, TODAY, nonpay)["step"] == "go"
    s = rules.merge(s, {"pay": "비급여"}, "reply", True)
    assert rules.decide(s, 1, TODAY)["cases"] == [{"generation": 4, "visit": "통원", "pay": "비급여"}]


def test_does_not_ask_pay_before_treatment_or_for_coverage():
    assert "pay" not in rules.decide(first(join_year=2022, visit="통원"), 0, TODAY)["missing"]
    s = rules.merge({}, {"kinds": ["coverage"], "join_year": 2022, "items": [{"name": "MRI"}]}, "new", False)
    assert rules.decide(s, 0, TODAY)["step"] == "go"


def test_unknown_pay_splits_cases_without_losing_generation():
    s = first(join_year=2022, visit="통원", items=[{"name": "MRI", "amount": 1}], unknown=["pay"])
    assert [c["pay"] for c in rules.decide(s, 0, TODAY)["cases"]] == ["급여", "비급여"]
    s = first(items=[{"name": "MRI", "amount": 1}])  # 세대 · 급여 · 입원까지 다 모르면 8개 → 입원/통원은 나누지 않는다
    got = rules.decide(s, rules.MAX_ASK, TODAY)["cases"]
    assert {(c["generation"], c["pay"]) for c in got} == {(g, p) for g in (4, 5) for p in rules.PAYS}
    assert len(got) == rules.MAX_CASES and {c["visit"] for c in got} == {None}


def test_count_is_merged_into_the_treatment():
    s = first(items=[{"name": "도수치료", "amount": None}])
    s = rules.merge(s, {"items": [{"name": None, "amount": 100000, "count": 3}]}, "reply", True)
    assert s["items"] == [{"name": "도수치료", "amount": 100000, "count": 3}]
    s = rules.merge(s, {"items": [{"name": None, "amount": None, "count": 5}]}, "reply", True)
    assert s["items"][0]["count"] == 5


def test_pay_and_hospital_are_dropped_on_new_question():
    s = rules.merge(first(pay="비급여", hospital="의원"), {"kinds": ["coverage"]}, "new", False)
    assert s["pay"] is None and s["hospital"] is None


# ── 12/30 코드 리뷰에서 나온 것 ──
def yes(name):
    return True


def test_followup_while_asking_is_a_new_question():
    s = first(generation=3, kinds=["coverage"], items=[{"name": "MRI"}])
    assert rules.decide(s, 0, TODAY)["step"] == "unsupported"
    new = {"kinds": ["claim"]}
    assert not rules.is_reply(s, new, "followup", True)
    plan = rules.decide(rules.merge(s, new, "followup", True), 0, TODAY)
    assert plan["step"] == "go" and "3세대라면" in plan["notice"]
    assert rules.is_reply(s, {"kinds": ["coverage"], "join_year": 2023}, "followup", True)  # LLM이 답을 followup으로 잘못 적음


def test_switch_after_stated_generation():
    s = rules.merge(first(generation=3), {"switched": True, "switch_year": 2023}, "reply", True)
    assert rules.generations(s, TODAY) == [4]
    assert rules.generations(first(generation=3, switched=True, switch_year=2023), TODAY) == [4]  # 한 번에 말함


def test_switch_in_may_2026_never_asks_join_date():
    for join in ({}, {"join_year": 2015, "join_month": 3}):
        s = first(kinds=["coverage"], switched=True, switch_year=2026, switch_month=5, items=[{"name": "MRI"}], **join)
        text = rules.decide(s, 0, TODAY)["text"]
        assert "None" not in text and "가입하셨나요" not in text and "5월 6일" in text


def test_switch_to_fourth_can_be_renewed():
    s = first(join_year=2015, switched=True, switch_year=2021, switch_month=8)
    assert rules.generations(s, TODAY) == [4, 5] and "재가입됐을 수" in rules._ask_generation(s, TODAY)
    assert rules.generations(rules.merge(s, {"switched": False}, "reply", True), TODAY) == [4]
    assert rules.generations(rules.merge(s, {"switched": True}, "reply", True), TODAY) == [5]
    assert rules.generations(rules.merge(s, {"generation": 4}, "reply", True), TODAY) == [4]


def test_dropped_generation_is_told():
    s = first(kinds=["coverage"], join_year=2021, items=[{"name": "MRI"}], unknown=["join_date"])
    plan = rules.decide(s, 0, TODAY)
    assert plan["step"] == "go" and "3세대라면" in plan["notice"]
    assert "가입 시기를 몰라" in rules.decide(first(kinds=["coverage"], items=[{"name": "MRI"}], unknown=["join_date"]), 0, TODAY)["notice"]


def test_general_question_from_old_generation_is_unsupported():
    assert rules.decide(first(kinds=["general"], generation=2), 0, TODAY)["step"] == "unsupported"


def test_changed_amount_replaces_and_same_treatment_twice_is_kept():
    s = first(items=[{"name": "도수치료", "amount": 150000}])
    assert [i["amount"] for i in rules.merge(s, {"items": [{"name": None, "amount": 200000}]}, "followup", False)["items"]] == [200000]
    for second in ("도수치료", None):
        got = first(items=[{"name": "도수치료", "amount": 150000}, {"name": second, "amount": 100000}])["items"]
        assert [(i["name"], i["amount"]) for i in got] == [("도수치료", 150000), ("도수치료", 100000)]


def test_asks_severe_only_when_it_changes_the_answer():
    s = first(generation=5, visit="통원", pay="비급여", items=[{"name": "도수치료", "amount": 100000}])
    plan = rules.decide(s, 0, TODAY, by_severe=yes)
    assert plan["missing"] == ["severe"] and "산정특례" in plan["text"]
    assert rules.decide(rules.merge(s, {"severe": False}, "reply", True), 1, TODAY, by_severe=yes)["step"] == "go"
    assert rules.decide(rules.merge(s, {"unknown": ["severe"]}, "reply", True), 1, TODAY, by_severe=yes)["step"] == "go"
    for other in ({"generation": 4}, {"pay": "급여"}):
        assert rules.decide({**s, **other}, 0, TODAY, by_severe=yes)["step"] == "go"
    assert rules.decide(s, 0, TODAY)["step"] == "go"  # 대상인지와 상관없는 치료


def test_asks_days_for_room_only():
    s = first(generation=4, visit="입원", pay="비급여", items=[{"name": "1인실", "amount": 3000000}])
    assert rules.decide(s, 0, TODAY, per_day=yes)["missing"] == ["days"]
    assert rules.decide(rules.merge(s, {"days": 3}, "reply", True), 1, TODAY, per_day=yes)["step"] == "go"


# ── 답이 달라질 때만 묻기 ──
def same_rule(name, pay):
    """coverage.by_visit 대신: 입원 · 통원 규칙이 같은 치료"""
    return False


def test_amount_without_treatment_name_uses_general_rule():
    s = first(generation=4, visit="통원", pay="급여", items=[{"name": None, "amount": 8000}])
    assert rules.decide(s, 0, TODAY)["step"] == "go"
    assert rules.decide({**s, "visit": None}, 0, TODAY)["missing"] == ["visit"]  # 입원 · 통원은 공제가 다르다
    assert rules.decide({**s, "pay": None}, 0, TODAY)["missing"] == ["treatment"]


def test_nonpay_without_treatment_name_still_asks_severe():
    s = first(generation=5, visit="통원", pay="비급여", items=[{"name": None, "amount": 200000}])
    assert rules.decide(s, 0, TODAY, by_severe=yes)["missing"] == ["severe"]
    assert rules.decide({**s, "severe": False}, 0, TODAY, by_severe=yes)["step"] == "go"


def test_visit_is_not_asked_when_rule_is_the_same():
    s = first(generation=4, pay="비급여", items=[{"name": "체외충격파", "amount": 50000}])
    assert rules.decide(s, 0, TODAY)["missing"] == ["visit"]
    plan = rules.decide(s, 0, TODAY, by_visit=same_rule)
    assert plan["step"] == "go" and plan["cases"] == [{"generation": 4, "visit": None, "pay": "비급여"}]


def test_coverage_with_topic_does_not_ask_treatment():
    s = rules.merge({}, {"kinds": ["coverage"], "generation": 4}, "new", False)
    assert rules.decide(s, 0, TODAY)["missing"] == ["treatment"]
    assert rules.decide({**s, "topic": "우울증"}, 0, TODAY)["step"] == "go"
    assert rules.decide({**s, "topic": "우울증", "generation": None}, 0, TODAY)["missing"] == ["generation"]
    assert rules.merge({**s, "topic": "우울증"}, {"kinds": ["coverage"]}, "new", False)["topic"] is None
