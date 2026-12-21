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
