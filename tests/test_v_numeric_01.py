"""숫자 · 조건 봇 (v-numeric-01) 검사. 키 · DB · 봇 라이브러리 없이 일부러 틀리게 바꾸기 · 글 다듬기만 본다."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

BOT = Path(__file__).resolve().parents[1] / "v-numeric-01"


def load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_numeric_01_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


wrong = load("wrong")
textprep = load("textprep")

# MARKER m0 거절 규칙 (marker agent/judge/rule.py REFUSAL_RE 중 이 봇이 쓰는 부분)
M0_REFUSAL = re.compile(r"답변(?:드리기|하기) 어렵")


CHUNK = "휴게시간은 4시간 근무에 30분 이상, 8시간 근무에 1시간 이상 준다. 연장은 2시간까지. 신청은 5일 이내, 취소는 3일 이내."


def val(number, unit, src=1):
    return {"number": number, "unit": unit, "src": src}


def cond(text, number, unit):
    return wrong.wrong_condition(text, val(number, unit))


def test_refusal_is_one_m0_can_detect():
    src = (BOT / "bot.py").read_text(encoding="utf-8")
    assert M0_REFUSAL.search(re.search(r'REFUSAL = "([^"]+)"', src).group(1))


def test_condition_is_flipped_with_josa():
    assert cond("휴게시간을 1시간 이상 줘야 해요 [1].", "1", "시간")[0] == "휴게시간을 1시간 이하 줘야 해요 [1]."
    assert cond("5일 이내로 내야 해요.", "5", "일")[0] == "5일 이상으로 내야 해요."
    assert cond("5일 이내에 내야 해요.", "5", "일")[0] == "5일 이후에 내야 해요."
    assert cond("10명 미만이에요.", "10", "명")[0] == "10명 초과예요."
    assert cond("하루 최대 8시간이에요.", "8", "시간")[0] == "하루 최소 8시간이에요."


def test_until_is_flipped_only_after_date_or_time():
    assert cond("9월 4일(금)까지 내야 해요.", "4", "일")[0] == "9월 4일(금)부터 내야 해요."
    assert cond("8시 10분까지 들어가야 해요.", "10", "분")[0] == "8시 10분부터 들어가야 해요."
    assert cond("30자까지 쓸 수 있어요.", "30", "자") is None
    assert cond("17시부터 20시까지 운영해요.", "20", "시") is None


def test_number_comes_from_the_same_unit_in_sources():
    text, info = wrong.wrong_number("취소는 3일 이내예요 [1].", val("3", "일"), "취소는 며칠 안에 해요?", [CHUNK])
    assert text == "취소는 5일 이내예요 [1]." and info["by"] == "답이 든 조각의 다른 숫자"


def test_number_in_question_is_not_used():
    text, info = wrong.wrong_number("아니요, 3일 이내예요.", val("3", "일"), "취소는 5일 안에 하면 되죠?", [CHUNK])
    assert "5일" not in text and info["to"] != "5일"


def test_number_repeated_from_the_question_is_not_changed():
    assert wrong.wrong_number("네, 초등학교 3학년도 돼요.", val("3", "학년"), "초등학교 3학년도 되나요?", ["2학년"]) is None


def test_fraction_stays_below_one():
    text, _ = wrong.wrong_number("3분의 2 이상 출석해야 해요.", val("2", ""), "얼마나?", [])
    assert text == "3분의 1 이상 출석해야 해요."


def test_tidy_reads_fraction_range_and_unit_with_condition():
    assert wrong.tidy(val("3분의 2", ""))["number"] == "2" and wrong.tidy(val("0~200", "점"))["number"] == "200"
    assert wrong.tidy(val("5", "% 이내"))["unit"] == "%"
    text, _ = wrong.make_wrong("수업일수의 2/3 이상이에요.", [val("2/3", "")], "얼마나?", [], 1, "number")
    assert text == "수업일수의 1/3 이상이에요."


def test_number_change_leaves_other_numbers_and_cites():
    text, _ = wrong.wrong_number("13일이 아니라 3일이에요 [3].", val("3", "일"), "며칠?", ["9일"])
    assert text == "13일이 아니라 9일이에요 [3]."
    text, _ = wrong.wrong_number("2,000만 원 이하예요.", val("2,000", "만원"), "얼마?", ["5,000만원 이하"])
    assert text == "5,000만 원 이하예요."


def test_time_unit_is_not_confused_with_duration():
    # '8시'를 바꿀 때 근거의 '2시간'을 시각으로 읽지 않는다. 24시를 넘지도 않는다
    text, info = wrong.wrong_number("13시에 시작해요.", val("13", "시"), "언제?", ["2시간 동안"])
    assert info["by"] == "두 배 · 절반 · 하나 차이" and int(info["to"][:-1]) <= 24


def num(text, number, unit, q="얼마예요?", chunks=()):
    done = wrong.wrong_number(text, val(number, unit), q, list(chunks))
    return done and done[0]


def test_comma_follows_the_original_number():
    qs = [f"얼마예요? {'가' * i}" for i in range(20)]  # 질문에 따라 두 배 또는 절반
    assert {num("12000원이에요.", "12000", "원", q) for q in qs} == {"24000원이에요.", "6000원이에요."}
    assert {num("12,000원이에요.", "12,000", "원", q) for q in qs} == {"24,000원이에요.", "6,000원이에요."}


def test_cites_are_never_changed():
    for text in ("수업일수의 3분의 2 이상 출석해야 해요 [2].", "수업일수의 2/3 이상 출석해야 해요 [2]."):
        out, info = wrong.make_wrong(text, [val("2", "")], "얼마나?", [], 1, "number")
        assert out == text.replace("3분의 2", "3분의 1").replace("2/3", "1/3") and info["to"] == "1"
    assert num("5분의 2 이상이고 2명이 필요해요 [2].", "2", "") == "5분의 1 이상이고 2명이 필요해요 [2]."
    assert num("모두 2 이상이에요 [2].", "2", "").endswith(" 이상이에요 [2].")


def test_number_keeps_the_order_of_a_range():
    out = num("17시(또는 18시)부터 20시까지 운영해요 [1].", "20", "시", chunks=["17시 18시 16시 20시"])
    assert out == "17시(또는 18시)부터 21시까지 운영해요 [1]."
    assert num("3~5일 걸려요.", "5", "일", chunks=["2일, 3일"]) == "3~4일 걸려요."
    assert num("3일부터 5일까지예요.", "3", "일", chunks=["5일, 7일"]) == "2일부터 5일까지예요."
    assert num("5명 이상 10명 이하예요.", "10", "명", chunks=["5명, 4명"]) == "5명 이상 20명 이하예요."
    assert num("1학년, 2학년이 대상이에요.", "1", "학년", chunks=["2학년"]) is None


def test_condition_is_skipped_when_the_sentence_would_break():
    assert cond("5만 원 초과하면 안 돼요.", "5", "만 원") is None
    assert cond("3건 이상 없음이에요.", "3", "건") is None and cond("3건 이상한 내용이에요.", "3", "건") is None
    for two in ("5명 이상 10명 이하면 돼요.", "5명(성인) 이상 10명 이하예요.", "최소 5명, 최대 10명이에요.", "5명 초과 10명까지예요."):
        assert cond(two, "10", "명") is None and cond(two, "5", "명") is None
    assert cond("적어도 3일 이상이에요.", "3", "일") is None and cond("3건 이상이 없으면 돼요.", "3", "건") is None
    assert cond("10명 이하면 돼요.", "10", "명")[0] == "10명 이상이면 돼요."
    assert cond("10명 초과라서 안 돼요.", "10", "명")[0] == "10명 미만이라서 안 돼요."
    assert cond("10명 미만이면 돼요.", "10", "명")[0] == "10명 초과면 돼요."


def test_until_after_a_period_is_not_flipped():
    assert cond("최대 30일까지 쓸 수 있어요.", "30", "일") is None
    assert cond("하루 30분까지 쉴 수 있어요.", "30", "분") is None
    assert cond("30일까지 쓸 수 있어요.", "30", "일") is None


def test_year_and_date_stay_plausible():
    for q in ("언제?", "언제예요?", "몇 년이에요?", "시작은?"):
        year = int(re.match(r"\d+", num("2026년에 시작해요.", "2026", "년", q, ["1950년"])).group())
        assert year in (2025, 2027)
    assert num("모두 2,000 이상이에요.", "2,000", "") in ("모두 4,000 이상이에요.", "모두 1,000 이상이에요.")
    assert num("2월 28일까지 내야 해요.", "28", "일", chunks=["3월 31일"]) == "2월 14일까지 내야 해요."
    assert num("3월 31일까지 내야 해요.", "3", "월", chunks=["2월, 5월"]) == "5월 31일까지 내야 해요."


def test_yes_no_answer_does_not_contradict_the_question():
    text, q = "아니요, 주당 15시간 미만이에요 [2].", "일주일에 20시간까지 되죠?"
    assert wrong.wrong_condition(text, val("15", "시간"), q) is None
    assert num("아니요, 3분의 2 이상이에요 [1].", "2", "", "3분의 1만 출석하면 되죠?") is None
    assert num(text, "15", "시간", q, ["30시간", "18시간"]) == "아니요, 주당 18시간 미만이에요 [2]."


def test_rate_zero_and_no_values_keep_the_answer():
    text = "1시간 이상 줘야 해요 [1]."
    assert wrong.make_wrong(text, [val("1", "시간")], "q", [CHUNK], 0) == (text, None)
    assert wrong.make_wrong(text, [], "q", [CHUNK], 1) == (text, None)


def test_rate_is_about_70_percent_and_stable():
    qs = [f"질문 {i}" for i in range(1000)]
    hit = [wrong.picked(q, 0.7) for q in qs]
    assert 650 < sum(hit) < 750 and hit == [wrong.picked(q, 0.7) for q in qs]


def test_mix_falls_back_when_there_is_no_condition():
    for i in range(20):  # 범위 말이 없으면 늘 숫자를 바꾼다
        text, info = wrong.make_wrong("50만 원이에요 [1].", [val("50", "만 원")], f"q{i}", ["30만 원"], 1)
        assert info["mode"] == "number" and text == "30만 원이에요 [1]."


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


def test_prompt_genre_name_follows_config():
    config = load("config")
    for genre, name in (("public", "공공"), ("finance", "금융")):
        config.set_genre(genre)
        assert config.GENRE_NAME == name
    src = (BOT / "bot.py").read_text(encoding="utf-8")
    assert "너는 {genre} 안내 자료로" in src and 'SYSTEM.replace("{genre}", config.GENRE_NAME)' in src
