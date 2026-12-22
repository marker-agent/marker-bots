"""의역 봇 (v-paraphrase-01) 검사. 키 · DB · 모델 없이 계산 도구 · 자료 번호 · 근거 번호 · 그래프 모양만 본다."""

from __future__ import annotations

import importlib.util
import re
import sys
from pathlib import Path

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-paraphrase-01"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_paraphrase_01_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = mod  # LangGraph가 State 타입 힌트를 읽을 때 필요
    spec.loader.exec_module(mod)
    return mod


agent = _load("agent")
config = _load("config")


def test_calculate():
    assert agent.calculate("10,000,000 * 1.05") == "10,500,000"
    assert agent.calculate("1/3") == "0.333333"
    assert agent.calculate("70000000 <= 100000000") == "참" and agent.calculate("2 > 3") == "거짓"
    assert agent.calculate("10 × 3 ÷ 2") == "15"


def test_calculate_refuses_code_and_huge_power():
    assert agent.calculate("__import__('os').system('ls')").startswith("계산 오류")
    assert agent.calculate("10 ** 10 ** 10").startswith("계산 오류")
    assert agent.calculate("1 / 0").startswith("계산 오류")


def test_register_numbers_chunks_in_first_seen_order():
    seen: list[dict] = []
    a, b, c = ({"chunk_id": x} for x in ("fin01-p1-c1", "fin01-p2-c1", "fin02-p5-c1"))
    assert agent.register(seen, [a, b]) == [1, 2]
    assert agent.register(seen, [b, c]) == [2, 3]  # 다시 본 조각은 같은 번호
    assert [h["chunk_id"] for h in seen] == ["fin01-p1-c1", "fin01-p2-c1", "fin02-p5-c1"]


def test_format_hits_shows_number_source_page():
    hits = [{"source": "FIN-D01 금전거래.pdf", "page": 13, "text": "연 5%"}]
    assert agent.format_hits(hits, [4]) == "[4] (FIN-D01 금전거래.pdf 13쪽)\n연 5%"
    assert agent.format_hits([], []) == "찾은 자료가 없어요."


def test_clean_cites():
    text, cites = agent.clean_cites("1,050만원이에요[1][7]. 연 5%예요[2, 3].", {1, 2, 3})
    assert cites == [1, 2, 3] and "[7]" not in text and "[2][3]" in text


def test_not_found_is_a_refusal_m0_can_detect():
    assert re.search(r"답변(?:드리기|하기) 어렵", agent.NOT_FOUND)


def test_message_text():
    assert agent.message_text("답") == "답"
    assert agent.message_text([{"type": "text", "text": "가"}, {"type": "text", "text": "나"}]) == "가나"


def test_config():
    assert config.MODE in config.MODES == ("paraphrase", "verbatim")
    assert config.INDEX_BOT == "v-table-01" and config.INDEX_VERSION == 6 and config.INDEX_PREFIX == "fin"


def test_graph_shape():
    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    sys.path.insert(0, str(BOT))
    try:
        bot = _load("bot")
    finally:
        sys.path.remove(str(BOT))
        for name in ("config", "agent", "retrieval"):  # 다른 봇 테스트와 같은 이름 모듈이 안 섞이게
            sys.modules.pop(name, None)
    edges = {(e.source, e.target) for e in bot.app.get_graph().edges}
    assert edges == {("__start__", "agent"), ("agent", "tools"), ("agent", "finish"), ("tools", "agent"), ("finish", "__end__")}
    assert set(bot.STYLE) == set(config.MODES)
    assert [t.name for t in bot.TOOLS] == ["search", "read_page", "calculate"]
    for domain, name in bot.config.GENRE_KO.items():  # 장르를 바꾸면 프롬프트 · 도구 설명이 따라감
        bot.config.DOMAIN = domain
        assert bot.system_prompt("paraphrase").startswith(f"너는 {name} 안내 문서로") and "{genre}" not in bot.system_prompt("verbatim")
        assert bot.genre_tools()[0].description.startswith(f"{name} 안내 문서에서")


def test_check_verbatim_ratio_and_behavior():
    check = _load("check")
    src = ["예금보호한도를 현행 5천만원에서 1억원으로 상향합니다."]
    assert check.verbatim_ratio("예금보호한도를 현행 5천만원에서 1억원으로 상향합니다 [1]", src) == 1.0
    assert check.verbatim_ratio("이제 은행마다 1억원까지 지켜 줘요", src) == 0.0
    out = {"answer": "1억원까지 보호돼요 [1]", "meta": {"refused": False}}
    assert check.behavior({"kind": "계산", "gold_answer": "1억원"}, out) == "맞음"
    assert check.behavior({"kind": "계산", "gold_answer": "2억원"}, out) == "틀림"
    assert check.behavior({"kind": "함정"}, {"answer": "x", "meta": {"refused": True}}) == "거절"
