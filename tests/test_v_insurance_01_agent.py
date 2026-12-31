"""실손보험 챗봇 (v-insurance-01)의 검색 · 에이전트 · 확인 단계 검사. 가짜 LLM을 써서 키 · DB · LangChain 없이 돈다."""

from __future__ import annotations

import importlib
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
import insurance_fake_chunks  # noqa: E402

BOT = Path(__file__).resolve().parents[1] / "v-insurance-01"
NAMES = ("agent", "calc", "check", "config", "coverage", "retrieval")


@pytest.fixture(scope="module")
def bot():
    """다른 봇에도 check · config · retrieval이 있어서 이 폴더 것을 새로 읽고, 끝나면 되돌린다."""
    old = {n: sys.modules.pop(n, None) for n in NAMES}
    sys.path.insert(0, str(BOT))
    got = SimpleNamespace(**{n: importlib.import_module(n) for n in NAMES}, fake_chunks=insurance_fake_chunks)
    got.retrieval._load, got.retrieval._similar = insurance_fake_chunks.load, insurance_fake_chunks.similar  # DB 대신
    yield got
    sys.path.remove(str(BOT))
    for n, m in old.items():
        sys.modules.pop(n, None)
        if m is not None:
            sys.modules[n] = m


class FakeLLM:
    """정해 둔 차례대로 답한다. 글이면 답, (이름, 인자) 목록이면 도구 호출, 함수면 메시지를 보고 만든 답."""

    def __init__(self, *turns):
        self.turns, self.seen = list(turns), []

    def bind_tools(self, tools):
        return self

    def invoke(self, messages):
        self.seen.append(list(messages))
        turn = self.turns.pop(0)
        if callable(turn):
            turn = turn(messages)
        if isinstance(turn, str):
            return SimpleNamespace(content=turn, tool_calls=[])
        return SimpleNamespace(content="", tool_calls=[{"name": n, "args": a, "id": f"c{i}"} for i, (n, a) in enumerate(turn)])


def slots(**over) -> dict:
    return {"kinds": ["amount"], "generation": 4, "visit": "통원", "pay": None, "hospital": None, "company": None,
            "items": [{"name": "도수치료", "amount": 150000, "count": None}], **over}


def case(gen=4, visit="통원", pay=None) -> dict:
    return {"generation": gen, "visit": visit, "pay": pay}


Q = "도수치료 15만 원 냈는데 얼마 돌려받아요?"
FIND4 = [("find_rules", {"generation": 4, "treatment": "도수치료"})]


# ── 검색 ──
def test_search_filters_generation_and_company(bot):
    for gen in (4, 5):
        got = bot.retrieval.search("도수치료 보장 한도", gen)
        assert got and {(c["meta"]["generation"], c["meta"]["company"]) for c in got} == {(gen, "표준")}
    got = bot.retrieval.search("도수치료 350만원 50회 보상한도", 4, "삼성")
    assert {c["meta"]["company"] for c in got} == {"표준", "삼성화재"}
    assert bot.retrieval.company_name("삼성생명") is None


def test_search_brings_referred_clause(bot):
    hit = next(c for c in bot.fake_chunks.CHUNKS if c["meta"].get("clause_no") == "제8조")
    assert "제7조" in {c["meta"].get("clause_no") for c in bot.retrieval._referred(hit, "보험금 청구 서류")}


def test_search_returns_nothing_for_unrelated_words(bot):
    assert bot.retrieval.search("김치찌개 끓이는 법", 4) == []


def test_fake_chunks_follow_team_format(bot):
    ids = [c["chunk_id"] for c in bot.fake_chunks.CHUNKS]
    assert len(ids) == len(set(ids)) and 20 <= len(ids) <= 40
    for c in bot.fake_chunks.CHUNKS:
        assert f"-p{c['page']}-c" in c["chunk_id"] and None not in c["meta"].values()


# ── 확인 ──
@pytest.mark.parametrize("text, want", [
    ("15만 원", {150000}), ("3만5천원", {35000}), ("3만 5,000원", {35000}), ("5천만원 이내", {50_000_000}), ("105,000원", {105000}),
    ("1억 원", {100_000_000}), ("350만원과 2만원", {3_500_000, 20000}), ("5000원", {5000}), ("5천 원", {5000}), ("병원과 의원", set()),
    ("1억 2,000만 원", {120_000_000}), ("원래", set()),
])
def test_money(bot, text, want):
    assert bot.check.money(text) == want


def test_check_finds_wrong_numbers_and_marks(bot):
    src = [{"text": "350만원 이내에서 50회까지, 30%"}]

    def bad(text, must=()):
        return " ".join(bot.check.problems(text, src, [], [], Q, slots(), must))

    assert bad("1년에 350만원, 50회까지 보장돼요 [1].") == ""
    assert "근거 번호가 없어요" in bad("보장돼요.")
    assert "없는 근거 번호" in bad("보장돼요 [2].")
    assert "300,000원" in bad("30만원까지예요 [1].")
    assert "40%" in bad("40%를 부담해요 [1].")
    assert "60회" in bad("60회까지예요 [1].")
    must = [{"ok": True, "reason": "", "cases": [{"refund": 105000, "self": 45000, "steps": []}]}]
    assert "빠진 계산" in bad("보장돼요 [1].", must) and bad("10만 5천원 돌려받아요 [1].", must) == ""


def test_check_blocks_promise_when_not_calculable(bot):
    must = [{"ok": False, "reason": "보상하지 않아요.", "cases": []}]
    src = [{"text": "보상하지 않는 사항"}]
    assert bot.check.problems("15만 원을 돌려받을 수 있어요 [1].", src, [], [], Q, slots(), must)
    assert not bot.check.problems("보상하지 않는 치료라 낸 15만 원은 돌려받을 수 없어요 [1].", src, [], [], Q, slots(), must)


# ── 에이전트 ──
def test_answers_with_rule_and_calculator(bot):
    llm = FakeLLM(FIND4, [("calc_refund", {"rule_id": "g4-nonpay-physio", "amount": 150000})],
                  "105,000원을 돌려받을 수 있어요 [1]. 30%인 45,000원을 빼요 [1].")
    out = bot.agent.answer(Q, slots(), [case()], llm)
    assert out["checked"] == "ok" and not out["refused"] and "올해 처음" in out["text"]
    assert out["calcs"][0]["cases"][0]["refund"] == 105000 and out["calcs"][0]["item"] == "도수치료"
    assert out["sources"][0]["page"] == 22 and out["rules"][0]["id"] == "g4-nonpay-physio"


def test_wrong_amount_is_rewritten_once_then_code_answers(bot):
    fixed = FakeLLM(FIND4, "120,000원 돌려받아요 [1].", "105,000원 돌려받아요 [1].")
    assert bot.agent.answer(Q, slots(), [case()], fixed)["checked"] == "rewritten"
    assert "120,000원" in fixed.seen[-1][-1]["content"] and "105,000원" in fixed.seen[-1][-1]["content"]
    stuck = bot.agent.answer(Q, slots(), [case()], FakeLLM(FIND4, "120,000원 돌려받아요 [1].", "그래도 120,000원이에요 [1]."))
    assert stuck["checked"] == "code" and "105,000원" in stuck["text"] and "120,000원" not in stuck["text"]
    assert not bot.check.problems(stuck["text"], stuck["sources"], stuck["calcs"], stuck["rules"], Q, slots(), stuck["calcs"])


def test_answers_even_if_llm_calls_no_tool_or_gives_up(bot):
    out = bot.agent.answer(Q, slots(), [case()], FakeLLM("근거없음", "근거없음"))
    assert out["checked"] == "code" and "105,000원" in out["text"] and out["sources"]


def test_refuses_without_evidence(bot):
    s = slots(kinds=["general"], items=[])
    for turns in (("아마 될 거예요.",), ([("search_terms", {"query": "보험금 청구 서류"})], "근거없음")):
        out = bot.agent.answer("드론 사고도 되나요?", s, [case(None, None)], FakeLLM(*turns))
        assert out["refused"] and "답변드리기 어렵" in out["text"] and out["sources"] == []


def test_rule_table_alone_is_enough_evidence(bot, monkeypatch):
    monkeypatch.setattr(bot.retrieval, "at_page", lambda *a, **k: None)  # 색인에 그 쪽이 없을 때
    s = slots(kinds=["coverage"])
    out = bot.agent.answer("도수치료 보장돼요?", s, [case()], FakeLLM(FIND4, "보장돼요 [1]."))
    assert out["checked"] == "ok" and out["sources"][0]["chunk_id"].startswith("rule-") and out["sources"][0]["page"] == 22


def test_fifth_generation_must_split_severe_and_not(bot):
    s = slots(generation=5)
    find = [("find_rules", {"generation": 5, "treatment": "도수치료"})]
    out = bot.agent.answer(Q, s, [case(5)], FakeLLM(find, "105,000원 돌려받아요 [1].", "105,000원 돌려받아요 [1]."))
    assert out["checked"] == "code" and "산정특례" in out["text"] and "보상하지 않" in out["text"]
    good = "산정특례 대상 질환이면 105,000원을 돌려받아요 [1]. 아니면 보상하지 않아요 [2]."
    assert bot.agent.answer(Q, s, [case(5)], FakeLLM(find, good))["checked"] == "ok"


def test_fifth_generation_pay_outpatient_gives_no_amount(bot):
    s = slots(generation=5, pay="급여", items=[{"name": "엑스레이", "amount": 50000, "count": None}])
    find = [("find_rules", {"generation": 5, "treatment": "엑스레이", "visit": "통원", "pay": "급여"})]
    out = bot.agent.answer("엑스레이 5만원", s, [case(5, pay="급여")], FakeLLM(find, "4만원 돌려받을 수 있어요 [1].", "4만원 돌려받을 수 있어요 [1]."))
    assert out["checked"] == "code" and "40,000원" not in out["text"] and "본인부담률" in out["text"] and "올해 처음" not in out["text"]


def test_calculator_rejects_amount_user_did_not_say(bot):
    desk = bot.agent.Desk(Q, slots(), [case()])
    desk.run("find_rules", {"generation": 4, "treatment": "도수치료"})
    assert "말한 금액이 아니에요" in desk.run("calc_refund", {"rule_id": "g4-nonpay-physio", "amount": 990000})
    assert "없는 규칙" in desk.run("calc_refund", {"rule_id": "x", "amount": 150000})
    assert "4]세대" in desk.run("find_rules", {"generation": 5})
    assert "잘못 불렀" in desk.run("find_rules", {"세대": 4}) and "없는 도구" in desk.run("x", {})
    assert not desk.calcs


def test_tool_rounds_are_limited(bot):
    llm = FakeLLM(*[FIND4] * bot.config.MAX_STEPS, "105,000원 돌려받아요 [1].")
    assert bot.agent.answer(Q, slots(), [case()], llm)["checked"] == "ok"
    assert len(llm.seen) == bot.config.MAX_STEPS + 1 and "도구는 그만" in llm.seen[-1][-1]["content"]


def test_count_and_hospital_from_user_are_used(bot):
    s = slots(hospital="종합병원", pay="급여", items=[{"name": "엑스레이", "amount": 50000, "count": 2}])
    desk = bot.agent.Desk("q", s, [case(pay="급여")])
    [c] = desk.expected()
    assert c["count"] == 2 and [x["refund"] for x in c["cases"]] == [60000]  # 5만원 - 2만원, 두 번


def test_special_limit_is_not_replaced_by_general_rule(bot):
    """4세대 비급여 MRI는 통원 1회 한도(20만원)가 없다: 40만원이면 28만원 (12/30 실제 LLM이 20만원으로 답함)."""
    s = slots(pay="비급여", items=[{"name": "MRI", "amount": 400000, "count": None}])
    desk = bot.agent.Desk("q", s, [case(pay="비급여")])
    assert "g4-nonpay-mri" in desk.run("find_rules", {"generation": 4}) and list(desk.rules) == ["g4-nonpay-mri"]
    desk.rules |= {r["id"]: r for r in bot.coverage.lookup(4, None, "통원", "비급여")}
    assert "g4-nonpay-mri" in desk.run("calc_refund", {"rule_id": "g4-nonpay-outpatient", "amount": 400000}) and not desk.calcs
    assert [c["cases"][0]["refund"] for c in desk.expected()] == [280000]


def test_out_of_scope_notice_is_not_repeated(bot):
    s = slots(kinds=["claim", "premium"], items=[])
    llm = FakeLLM([("search_terms", {"query": "보험금 청구 서류"})], "청구서를 내요 [1].\n\n보험료는 몰라요.")
    out = bot.agent.answer("서류는? 보험료는?", s, [case(None, None)], llm, "보험료는 몰라요.")
    assert out["text"] == "청구서를 내요 [1]."


# ── 12/30 코드 리뷰에서 나온 것 ──
def pays(bot, *items, **over):
    s = slots(pay="급여", items=[{"name": n, "amount": a, "count": None} for n, a in items], **over)
    return bot.agent.Desk("q", s, [case(pay="급여")]).expected()


def test_one_visit_is_deducted_once(bot):
    [c] = pays(bot, ("엑스레이", 20000), ("피검사", 15000), hospital="의원")
    assert c["cases"][0]["refund"] == 25000 and c["item"] == "엑스레이 · 피검사" and c["together"]
    [c] = pays(bot, ("엑스레이", 50000), ("피검사", 50000), hospital="의원")  # 금액이 같아도 빠지지 않는다
    assert c["amount"] == 100000


def test_same_treatment_twice_is_two_visits(bot):
    s = slots(items=[{"name": "도수치료", "amount": a, "count": None} for a in (150000, 100000)])
    assert [c["cases"][0]["refund"] for c in bot.agent.Desk("q", s, [case()]).expected()] == [105000, 70000]
    assert [c["amount"] for c in pays(bot, ("진료", 30000), ("진료", 20000), hospital="의원")] == [30000, 20000]


def test_combined_amount_from_calculator_and_notice(bot):
    s = slots(pay="급여", hospital="의원", items=[{"name": n, "amount": a, "count": None} for n, a in (("엑스레이", 20000), ("피검사", 15000))])
    llm = FakeLLM([("find_rules", {"generation": 4, "treatment": "엑스레이"})], [("calc_refund", {"rule_id": "g4-pay-outpatient", "amount": 20000})],
                  "25,000원을 돌려받아요 [1].")
    out = bot.agent.answer("엑스레이 2만원, 피검사 1만5천원", s, [case(pay="급여")], llm)
    assert out["checked"] == "ok" and "다른 날 받았다면" in out["text"] and "35,000원" in llm.seen[-1][-1]["content"]


def test_room_uses_days(bot):
    s = slots(visit="입원", items=[{"name": "1인실", "amount": 3000000, "count": None}])
    [c] = bot.agent.Desk("q", {**s, "days": 3}, [case(visit="입원")]).expected()
    assert c["cases"][0]["refund"] == 300000
    assert not bot.agent.Desk("q", s, [case(visit="입원")]).expected()[0]["ok"]


def test_severe_answer_needs_one_side_only(bot):
    s = slots(generation=5, severe=False)
    out = bot.agent.answer(Q, s, [case(5)], FakeLLM([("find_rules", {"generation": 5, "treatment": "도수치료"})], "보상하지 않아요 [1]."))
    assert out["checked"] == "ok" and [r["id"] for r in out["rules"]] == ["g5-no-nonsevere-physio"]
    assert "산정특례 대상 아님" in bot.agent.case_text([case(5)], False)


def test_search_never_uses_other_generation(bot):
    desk = bot.agent.Desk("q", slots(), [case()])
    desk.run("search_terms", {"query": "도수치료 한도", "generation": 5})
    assert desk.sources and {c["meta"]["generation"] for c in desk.sources} == {4}


@pytest.mark.parametrize("text", ["15만원을 받으실 수 있어요 [1].", "15만원을 모두 보상해요 [1].", "15만원이 지급돼요 [1].", "약관을 확인했어요 [1]."])
def test_uncovered_treatment_must_say_no(bot, text):
    must = [{"ok": False, "reason": "약관에서 보상하지 않는 항목이라 돌려받을 금액이 없어요.", "cases": []}]
    assert bot.check.problems(text, [{"text": ""}], [], [], Q, slots(), must)


def test_limit_sentence_is_not_a_promise(bot):
    rule = next(r for r in bot.coverage.RULES if r["id"] == "g5-pay-outpatient")
    must = [{"ok": False, "reason": "자기부담률이 약관만으로 정해지지 않아 금액을 계산할 수 없어요.", "cases": []}]
    text = "통원 1회에 20만원까지 보상해요 [1]. 영수증의 본인부담률이 필요해요 [1]."
    assert not bot.check.problems(text, [{"text": ""}], [], [rule], Q, slots(), must)


def test_swapped_amounts_are_caught(bot):
    must = [{"ok": True, "reason": "", "cases": [{"refund": 105000, "self": 45000, "steps": []}]}]

    def bad(text):
        return " ".join(bot.check.problems(text, [{"text": ""}], [], [], Q, slots(), must))

    for text in ("45,000원을 돌려받고 105,000원은 본인이 부담해요 [1].", "돌려받을 금액은 45,000원, 본인 부담은 105,000원이에요 [1].",
                 "낸 돈 15만원을 돌려받아요. 계산은 105,000원이에요 [1]."):
        assert "바뀌었어요" in bad(text), text
    for text in ("105,000원을 돌려받고 45,000원은 본인이 부담해요 [1].", "돌려받을 금액은 105,000원, 본인이 부담하는 금액은 45,000원이에요 [1].",
                 "15만원을 내셨으면 105,000원을 받아요 [1]."):
        assert bad(text) == "", text


@pytest.mark.parametrize("text, want", [("1천5백만원", 15_000_000), ("2천5백만 원", 25_000_000), ("3백50만원", 3_500_000), ("2백만원", 2_000_000),
                                        ("1천만 원", 10_000_000), ("1만 5백원", 10500), ("1.5만원", 15000)])
def test_money_with_mixed_units(bot, text, want):
    assert bot.check.money(text) == {want}


def test_rule_is_not_cited_with_another_clause(bot):
    desk = bot.agent.Desk("q", slots(), [case()])
    for id in ("g4-no-dental", "g4-no-pay-incontinence"):
        rule = next(r for r in bot.coverage.RULES if r["id"] == id)
        for n in desk.cite_rule(rule):
            chunk = desk.sources[n - 1]
            assert chunk["chunk_id"].startswith("rule-") or any(w in chunk["text"] for w in rule["keywords"])


def _index(bot, monkeypatch, *rows):
    """(id, 회사, 세대, meta, 글)로 만든 작은 색인. 비슷한 순서는 적은 순서다."""
    chunks = [{"chunk_id": i, "source": f"{i.split('-')[0]}.pdf", "page": 1, "text": text, "meta": {"company": co, "generation": gen, **meta}}
              for i, co, gen, meta, text in rows]
    monkeypatch.setattr(bot.retrieval, "_load", lambda: chunks)
    monkeypatch.setattr(bot.retrieval, "_similar", lambda q, ids, k: [(i, 0.6) for i in ids][:k])


def _found(bot, query="보험금 청구 서류", company="현대해상"):
    return [c["chunk_id"] for c in bot.retrieval.search(query, 4, company)]


def test_search_skips_future_terms_summary_and_law(bot, monkeypatch):
    body = {"policy_type": "보통약관", "clause_no": "제7조"}
    _index(bot, monkeypatch, ("a-p1-c1", "표준", 4, body, "보험금 청구 서류"),
           ("b-p1-c1", "표준", 4, {**body, "effective_date": "2999-01-01"}, "보험금 청구 서류 새 약관"),
           ("c-p1-c1", "현대해상", 4, {"policy_type": "요약서"}, "보험금 청구 서류 요약"),
           ("d-p1-c1", "현대해상", 4, {"policy_type": "관련 법규 · 의료법", "clause_no": "제3조"}, "보험금 청구 서류 법"),
           ("e-p1-c1", "현대해상", 4, {"policy_type": "별표", "clause_title": "별표1 장해분류표"}, "보험금 청구 장해"),
           ("f-p1-c1", "현대해상", 4, {"policy_type": "별표", "clause_title": "붙임1 용어의 정의"}, "청구 뜻"))
    assert _found(bot) == ["a-p1-c1", "f-p1-c1"]


def test_search_keeps_one_of_two_editions(bot, monkeypatch):
    meta, text = {"policy_type": "보통약관", "clause_no": "제10조"}, "보험수익자는 다음의 서류를 제출하고 보험금을 청구하여야 합니다"
    _index(bot, monkeypatch, ("a-p1-c1", "현대해상", 4, meta, text), ("b-p1-c1", "현대해상", 4, meta, text + "."),
           ("c-p1-c1", "표준", 4, meta, text))
    assert _found(bot) == ["a-p1-c1", "c-p1-c1"]  # 표준약관은 회사가 달라 남긴다


def test_search_finds_exact_word_that_vector_ranks_low(bot, monkeypatch):
    meta = {"policy_type": "보통약관"}
    _index(bot, monkeypatch, *[(f"a{i}-p1-c1", "표준", 4, meta, f"보험료 납입 안내 {i}") for i in range(25)],
           ("z-p1-c1", "표준", 4, meta, "MRI 보상 한도"))
    assert "z-p1-c1" in _found(bot, "MRI 한도", None)


def test_general_clause_is_cited_only_for_covered_rule(bot, monkeypatch):
    _index(bot, monkeypatch, ("a-p1-c1", "표준", 4, {"clause_no": "제5조"}, "보험가입금액은 5천만원 이내"))
    args = ("a.pdf", 1, "한도", "제5조", ["난임"])
    assert bot.retrieval.at_page(*args) is None
    assert bot.retrieval.at_page(*args, strict=False)["chunk_id"] == "a-p1-c1"
    assert bot.retrieval.at_page("a.pdf", 1, "한도", "제4조", ["난임"], strict=False) is None


def test_blank_words_from_llm_do_not_break_extract():
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_openai")
    import subprocess

    code = ("import bot; e = bot.Extract(**{'turn':'reply','kinds':['amount','x'],'join_year':'None','visit':'외래','generation':'4',"
            "'items':[{'name':'MRI','amount':'null'}],'no_more':'None'}); "
            "assert e.join_year is None and e.visit is None and e.generation == 4 and e.kinds == ['amount'] and e.items[0].amount is None and e.unknown == []")
    done = subprocess.run([sys.executable, "-c", code], cwd=BOT, capture_output=True, text=True)
    assert done.returncode == 0, done.stderr[-800:]


# ── 치료 이름 없이 답하기 · 비율 뒤바뀜 · 종합병원 ──
def test_unnamed_amount_uses_general_rule_and_tells_exceptions(bot):
    def run(pay, **over):
        s = slots(pay=pay, hospital="의원", items=[{"name": None, "amount": 80000, "count": None}], **over)
        llm = FakeLLM([("find_rules", {"generation": 4})], "틀린 답", "또 틀린 답")
        return bot.agent.answer("8만 원 냈어요", s, [case(pay=pay)], llm)
    r = run("급여")
    assert r["calcs"][0]["cases"][0]["refund"] == 64000 and bot.agent.UNNAMED not in r["text"]
    r = run("비급여")
    assert r["calcs"][0]["cases"][0]["refund"] == 50000 and bot.agent.UNNAMED in r["text"]


def test_unnamed_amount_keeps_exclusion_of_the_topic(bot):
    items = [{"name": None, "amount": 1000000, "count": None}]
    desk = bot.agent.Desk("", slots(pay="급여", visit="입원", topic="출산", items=items), [case(visit="입원", pay="급여")])
    assert [c["ok"] for c in desk.expected()] == [False]
    desk = bot.agent.Desk("", slots(pay="비급여", topic="건강검진 이상 소견", items=items), [case(pay="비급여")])
    assert [c["ok"] for c in desk.expected()] == [True]  # 검진 뒤 추가 검사는 보상한다


@pytest.mark.parametrize("text, bad", [
    ("본인부담금의 20%를 보장해요", [20]), ("20%에 해당하는 금액을 보상해요", [20]), ("80%를 본인이 부담해요", [80]),
    ("자기부담률은 80%예요", [80]), ("80%를 보장하고 20%를 부담해요", []), ("자기부담률 20%를 빼고 보상해요", []),
    ("자기부담률 20%가 보장되고", [20]), ("80%는 본인 부담이에요", [80]), ("80%가 보장돼요. 20%는 본인 부담이에요", []),
    ("20%를 공제한 뒤 지급해요", []), ("20%는 보장하지 않아요", []),
])
def test_swapped_percent_is_caught(bot, text, bad):
    rule = bot.coverage.lookup(4, None, "입원", "급여")
    assert bot.check._swapped_pct(text, rule) == bad
    half = bot.coverage.lookup(5, None, "통원", "비급여", False)
    assert bot.check._swapped_pct("50%를 보장해요. 50%를 부담해요", half) == []


def test_general_hospital_is_named_with_big_one(bot):
    line = bot.agent.rule_line(bot.coverage.lookup(4, None, "통원", "급여")[0])
    assert "병원 10,000원, 상급종합병원 · 종합병원 20,000원" in line


def test_total_of_different_treatments(bot):
    items = [{"name": "도수치료", "amount": 120000, "count": None}, {"name": "주사", "amount": 60000, "count": None}]
    s, cases = slots(pay="비급여", visit=None, items=items), [case(visit=None, pay="비급여")]
    ask, find = "도수 12만 원, 주사 6만 원 냈어요", [("find_rules", {"generation": 4, "treatment": "도수치료"})]
    each = "도수치료는 84,000원, 주사는 30,000원 돌려받아요 [1]."
    r = bot.agent.answer(ask, s, cases, FakeLLM(find, f"모두 114,000원 돌려받아요. {each}"))
    assert r["checked"] == "ok" and "모두 합하면" not in r["text"]
    r = bot.agent.answer(ask, s, cases, FakeLLM(find, each))
    assert r["checked"] == "ok" and "모두 합하면 114,000원" in r["text"]
    # 급여인지 몰라 경우를 나눈 것은 더하지 않는다
    split = bot.agent.Desk(ask, slots(items=items[1:]), [case(pay="급여"), case(pay="비급여")]).expected()
    assert len(split) == 2 and bot.check.total(split) is None
