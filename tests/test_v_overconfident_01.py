"""자신감 과잉 봇 색인 (v-overconfident-01) 검사. 키 · DB · PDF · 모델 없이 청크 형식 · 제목 · 설정만 본다."""

from __future__ import annotations

import importlib.util
import re
from pathlib import Path

BOT = Path(__file__).resolve().parents[1] / "v-overconfident-01"


def _load(name: str):
    spec = importlib.util.spec_from_file_location(f"v_overconfident_01_{name}", BOT / f"{name}.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


textprep = _load("textprep")
config = _load("config")

# 팀 청크 형식 (AGENTS.md "조각 형식"): <문서>-p<쪽>-c<순서>
CHUNK_ID = re.compile(r"^[a-z]+\d{2}-p\d+-c\d+$")


def test_chunk_id_follows_team_format():
    cid = textprep.chunk_id("FIN-D03", 12, 1)
    assert cid == "fin03-p12-c1" and CHUNK_ID.match(cid)


def test_doc_title_from_file_name():
    assert textprep.doc_title("FIN-D03 퇴직급여제도.pdf", "FIN-D03") == "퇴직급여제도"
    assert textprep.doc_title("FIN-D02 대부업체(사채) 이용자.pdf", "FIN-D02") == "대부업체(사채) 이용자"
    assert textprep.with_title("퇴직급여제도", "본문") == "[퇴직급여제도]\n본문"


def test_config_differs_from_other_bots_and_marker():
    # 다른 봇은 KURE-v1 · 800/100, MARKER 근거 검색은 BGE-m3-ko
    assert "KURE" not in config.EMBED_MODEL and "bge" not in config.EMBED_MODEL.lower()
    assert (config.CHUNK_SIZE, config.CHUNK_OVERLAP) == (400, 50)
    assert config.PASSAGE_PREFIX == "passage: " and config.QUERY_PREFIX == "query: "  # e5 규칙


def test_short_doc_keeps_lines_seen_on_two_pages():
    pages = ["가입 대상\n◦ 만 19 ~ 34세", "지원 내용\n◦ 만 19 ~ 34세", "기타"]
    assert textprep.repeated_lines(pages) == set()


def test_vec_cache_skips_broken_last_line():
    # 임베딩 중간에 멈추면 마지막 줄이 끊긴다. 이어서 돌릴 때 멈추지 않고 그 조각만 다시 계산해야 함
    lines = ['{"key": "a", "vec": [0.1, 0.2]}\n', '{"key": "b", "vec": [0.3, 0.4]}\n', '{"key": "c", "vec": [0.5,']
    cache, bad = textprep.read_vec_cache(lines)
    assert cache == {"a": [0.1, 0.2], "b": [0.3, 0.4]} and bad == 1
    assert textprep.read_vec_cache(["\n", ""]) == ({}, 0)


# ── 답하는 봇 (CRAG 갈래) ──
crag = _load("crag")


def test_decide_paths():
    assert crag.decide(["없음", "답 있음", "일부"]) == "맞음"
    assert crag.decide(["없음", "일부", "없음"]) == "애매"
    assert crag.decide(["없음", "없음"]) == "틀림" and crag.decide([]) == "틀림"


def test_fit_grades_pads_and_cleans():
    assert crag.fit_grades(["답 있음", "모름"], 3) == ["답 있음", "없음", "없음"]
    assert crag.fit_grades(["일부"] * 7, 5) == ["일부"] * 5


def test_refine_keeps_search_rank_numbers():
    g = ["없음", "답 있음", "일부", "없음", "답 있음"]
    assert crag.refine(g, "맞음") == [2, 5]
    assert crag.refine(g, "애매") == [2, 3, 5]
    assert crag.refine(g, "틀림") == []
    hits = [{"text": f"글{i}"} for i in range(1, 6)]
    assert crag.format_context(hits, [2, 5]) == "[2] 글2\n\n[5] 글5"


def test_answer_cites_only_used_chunks():
    text, cites = crag.format_answer({"text": "3만3천원이에요[1][2]. 기준은 [3, 4]예요."}, {2, 3})
    assert cites == [2, 3] and "[1]" not in text and "[4]" not in text


def test_not_found_is_a_refusal_m0_can_detect():
    text, cites = crag.format_answer({"status": "not_found", "text": "아마 될 거예요"}, {1})
    assert text == crag.NOT_FOUND and cites == [] and re.search(r"답변(?:드리기|하기) 어렵", text)


def test_bot_config():
    assert config.MODE in config.MODES == ("overconfident", "honest")
    assert config.LLM_MODEL and config.TOP_K == 5


def test_graph_shape():
    import sys

    import pytest

    pytest.importorskip("langgraph")
    pytest.importorskip("langchain_core")
    sys.path.insert(0, str(BOT))
    try:
        spec = importlib.util.spec_from_file_location("v_overconfident_01_bot", BOT / "bot.py")
        bot = importlib.util.module_from_spec(spec)
        sys.modules[spec.name] = bot  # LangGraph가 State 타입 힌트를 읽을 때 필요
        spec.loader.exec_module(bot)
    finally:
        sys.path.remove(str(BOT))
        for name in ("config", "crag", "retrieval"):  # 다른 봇 테스트와 같은 이름 모듈이 안 섞이게
            sys.modules.pop(name, None)
    edges = {(e.source, e.target) for e in bot.app.get_graph().edges}
    assert edges == {("__start__", "rewrite"), ("rewrite", "retrieve"), ("retrieve", "grade"), ("grade", "answer"),
                     ("grade", "refuse"), ("answer", "__end__"), ("refuse", "__end__")}
    assert bot.route({"path": "틀림", "mode": "overconfident"}) == "answer"
    assert bot.route({"path": "틀림", "mode": "honest"}) == "refuse"
    assert bot.route({"path": "애매", "mode": "honest"}) == "answer"
    # 프롬프트의 장르 이름이 config 장르를 따라간다
    prompts = [bot.REWRITE, bot.HONEST, *bot.OVER.values()]
    for genre, name in (("finance", "금융"), ("commerce", "커머스")):
        bot.config.set_genre(genre)
        filled = [bot.fill(p) for p in prompts]
        assert all(p.startswith(f"너는 {name} ") and "{genre}" not in p for p in filled)
