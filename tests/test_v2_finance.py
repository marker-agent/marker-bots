"""v2-finance 검색 부품 검사. rrf_fuse는 키 · Chroma 없이, tokenize는 kiwipiepy가 깔려 있을 때만 돈다."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

PATH = Path(__file__).resolve().parents[1] / "v2-finance" / "retrieval.py"
spec = importlib.util.spec_from_file_location("v2_finance_retrieval", PATH)
retrieval = importlib.util.module_from_spec(spec)
spec.loader.exec_module(retrieval)


def test_rrf_puts_doc_found_by_both_first():
    # 두 검색 모두에서 2등인 b가 한쪽에서만 1등인 a · c보다 위
    assert retrieval.rrf_fuse([["a", "b"], ["c", "b"]])[0] == "b"


def test_rrf_keeps_first_seen_order_on_tie():
    assert retrieval.rrf_fuse([["a"], ["c"]]) == ["a", "c"]


def test_rrf_includes_docs_from_only_one_ranking():
    assert set(retrieval.rrf_fuse([["a", "b"], []])) == {"a", "b"}


def test_tokenize_drops_particles_and_endings():
    pytest.importorskip("kiwipiepy")
    tokens = retrieval.tokenize("지방은행이 시중은행으로 전환하려면 최저자본금이 1,000억원 KOSPI")
    assert "은행" in tokens and "자본금" in tokens and "1,000" in tokens and "kospi" in tokens
    assert not {"이", "으로", "려면"} & set(tokens)
