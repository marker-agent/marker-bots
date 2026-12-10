"""v3-finance 검사: 버전마다 한 가지만 바꾸는 규칙대로, v3 검색 설정이 임베딩 말고는 v2와 같은지 본다.
키 · Chroma · 라이브러리 없이 돈다 (설정 값과 RRF 함수만 봄)."""

from __future__ import annotations

import ast
import importlib.util
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


v2 = load("v2_retrieval_t", ROOT / "v2-finance" / "retrieval.py")
v3 = load("v3_retrieval_t", ROOT / "v3-finance" / "retrieval.py")


def constants(path: Path) -> dict:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return {t.id: ast.literal_eval(n.value) for n in tree.body if isinstance(n, ast.Assign)
            for t in n.targets if isinstance(t, ast.Name) and t.id.isupper() and isinstance(n.value, ast.Constant)}


def test_v3_search_settings_same_as_v2():
    assert (v3.CANDIDATES, v3.RRF_K, v3.KEEP_TAGS) == (v2.CANDIDATES, v2.RRF_K, v2.KEEP_TAGS)
    assert v3.rrf_fuse([["a", "b"], ["c", "b"]]) == v2.rrf_fuse([["a", "b"], ["c", "b"]])


def test_v3_answer_settings_same_as_v2():
    keys = ("GEMINI_MODEL", "GEMMA_MODEL", "TEMPERATURE", "MAX_RETRIES", "K", "PROMPT")
    a, b = constants(ROOT / "v2-finance" / "bot.py"), constants(ROOT / "v3-finance" / "bot.py")
    assert {k: a[k] for k in keys} == {k: b[k] for k in keys}


def test_v3_uses_kure_without_truncating_finance_chunks():
    c = constants(ROOT / "v3-finance" / "kure_store.py")
    assert c["MODEL"] == "nlpai-lab/KURE-v1"
    assert c["MAX_SEQ_LENGTH"] >= 1024  # 금융 조각 가장 긴 것이 약 700토큰
