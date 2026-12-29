"""common/genre.py · common/embed_cache.py (키 · DB · 라이브러리 없이)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from common import embed_cache, genre  # noqa: E402


def test_genres_and_prefix():
    assert genre.GENRES == {"commerce": "com", "finance": "fin", "public": "pub", "education": "edu"}
    assert genre.id_like("finance") == "fin%"
    assert set(genre.NAMES) == set(genre.GENRES) and genre.NAMES["finance"] == "금융"
    assert genre.genre_of("edu06-p12-o2") == "education"
    assert genre.genre_of("xyz01-p1-c1") is None
    with pytest.raises(ValueError):
        genre.check("law")


def test_paths_and_chosen(tmp_path):
    p = genre.paths("public", tmp_path)
    assert p.PDF_DIR == tmp_path / "data" / "hf" / "marker-rag-dec2026-public" / "pdfs"
    assert p.EXAM.name == "public.jsonl"
    assert genre.chosen(None, "finance") == ["finance"]
    assert genre.chosen("all", "finance") == list(genre.GENRES)


def test_from_env(monkeypatch):
    monkeypatch.delenv("GENRE", raising=False)
    assert genre.from_env("education") == "education"
    monkeypatch.setenv("GENRE", "commerce")
    assert genre.from_env("education") == "commerce"


def test_load_env_reads_genre_without_override(monkeypatch, tmp_path):
    pytest.importorskip("dotenv")
    env = tmp_path / ".env"
    env.write_text("GENRE=public\n", encoding="utf-8")
    monkeypatch.delenv("GENRE", raising=False)
    genre.load_env(env)
    assert genre.from_env("education") == "public"
    monkeypatch.setenv("GENRE", "finance")  # 셸에서 준 값이 .env보다 먼저
    genre.load_env(env)
    assert genre.from_env("education") == "finance"


def test_embed_cache_reuses_and_skips_broken(tmp_path):
    path = tmp_path / "c.vec.jsonl"
    calls = []

    def fake(texts):
        calls.append(list(texts))
        return [[float(len(t))] for t in texts]

    assert embed_cache.embed(["a", "bb", "a"], fake, "m", path) == [[1.0], [2.0], [1.0]]
    assert calls == [["a", "bb"]]  # 같은 글은 한 번만
    with path.open("a", encoding="utf-8") as f:
        f.write('{"key": "cut')  # 중간에 멈춘 줄
    assert embed_cache.embed(["bb", "ccc"], fake, "m", path) == [[2.0], [3.0]]
    assert calls[-1] == ["ccc"]
    rows = [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.startswith('{"key": "') and line.endswith("}")]
    assert {r["key"] for r in rows} == {embed_cache.key("m", t) for t in ("a", "bb", "ccc")}


def test_numeric_chunk_id_follows_doc_id():
    import importlib.util

    spec = importlib.util.spec_from_file_location("v_numeric_01_textprep_g", Path(__file__).resolve().parent.parent / "v-numeric-01" / "textprep.py")
    tp = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tp)
    assert tp.chunk_id("FIN-D03 퇴직급여제도.pdf", 12, 1) == "fin03-p12-c1"
    assert tp.chunk_id("EDU-D06 도움자료.pdf", 5, 2, ocr=True) == "edu06-p5-o2"
    assert tp.exclude_pages("49-57") == set(range(49, 58))


def test_insurance_is_extra_genre(tmp_path):
    # 보험은 따로 색인하는 장르: id 앞부분 · 경로는 되지만 봇 4장르 · all에는 안 들어감
    assert genre.id_like("insurance") == "ins%"
    assert genre.genre_of("ins01-p23-c1") == "insurance"
    assert genre.paths("insurance", tmp_path).DOCS_CSV.parent.name == "marker-rag-dec2026-insurance"
    assert "insurance" not in genre.GENRES and "insurance" not in genre.chosen("all", "finance")
