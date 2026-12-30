"""LLM 한도 · 연결 오류는 503, 봇 고장은 그대로(500) 나가는지 본다.

CI에는 FastAPI · LangChain이 없어서 가짜 모듈을 끼워 app.py만 불러온다 (LLM · DB 안 부름).
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
BOTS = ["v-supreme-01", "v-numeric-01", "v-verbose-01", "v-table-01", "v-overconfident-01", "v-paraphrase-01",
        "v-insurance-01"]
OLLAMA_BOTS = ["v-verbose-01", "v-table-01"]


class ModelError(Exception):
    """langchain_core.exceptions.ModelError 대신. OpenAI · Gemini · NVIDIA 오류가 모두 이것을 물려받는다."""


class HTTPException(Exception):
    def __init__(self, status_code: int, detail: str = ""):
        self.status_code, self.detail = status_code, detail


class FastAPI:
    def __init__(self, **kwargs):
        pass

    def post(self, *args, **kwargs):
        return lambda fn: fn


def load_app(monkeypatch, bot: str, error: Exception):
    def ask(*args, **kwargs):
        raise error

    fakes = {
        "fastapi": {"FastAPI": FastAPI, "HTTPException": HTTPException},
        "pydantic": {"BaseModel": object},
        "langchain_core": {},
        "langchain_core.exceptions": {"ModelError": ModelError},
        "config": {"GENRE_NAME": "금융"},
        "bot": {"ask": ask},
    }
    for name, attrs in fakes.items():
        mod = ModuleType(name)
        vars(mod).update(attrs)
        monkeypatch.setitem(sys.modules, name, mod)
    spec = importlib.util.spec_from_file_location(f"{bot.replace('-', '_')}_app", ROOT / bot / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    return app


REQ = SimpleNamespace(message="질문", session_id=None)


@pytest.mark.parametrize("bot", BOTS)
def test_llm_error_is_503(monkeypatch, bot):
    app = load_app(monkeypatch, bot, ModelError("429 quota"))
    with pytest.raises(HTTPException) as err:
        app.chat(REQ)
    assert err.value.status_code == 503


@pytest.mark.parametrize("bot", OLLAMA_BOTS)
def test_ollama_connection_error_is_503(monkeypatch, bot):
    # Ollama가 꺼져 있으면 ModelError가 아니라 httpx 오류가 그대로 올라온다
    error = type("ConnectError", (Exception,), {"__module__": "httpx"})("refused")
    app = load_app(monkeypatch, bot, error)
    with pytest.raises(HTTPException) as err:
        app.chat(REQ)
    assert err.value.status_code == 503


@pytest.mark.parametrize("bot", BOTS)
def test_bot_bug_is_not_hidden(monkeypatch, bot):
    app = load_app(monkeypatch, bot, KeyError("봇 버그"))
    with pytest.raises(KeyError):
        app.chat(REQ)
