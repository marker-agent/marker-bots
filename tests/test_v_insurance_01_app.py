"""실손보험 챗봇 (v-insurance-01) API · 화면 검사. bot을 가짜로 바꿔 LLM을 부르지 않는다.

CI에는 FastAPI · Streamlit이 없어서, 없으면 그 검사만 건너뛴다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path
from types import ModuleType

import pytest

BOT = Path(__file__).resolve().parents[1] / "v-insurance-01"
SLOTS = {"join_year": 2022, "join_month": 3, "visit": "통원", "items": [{"name": "도수치료", "amount": 150000}]}
CHUNK = {"chunk_id": "ins22-p1-c1", "source": "약관.pdf", "page": 1, "text": "조항 글"}
# 숫자는 모양을 보려고 만든 값 (약관 숫자 아님)
FULL = {
    "answer": "1~2만 원이에요", "sources": [CHUNK], "llm": "가짜",
    "meta": {"status": "answer", "asked": 1, "slots": SLOTS,
             "calcs": [{"ok": True, "reason": "", "rule_id": "r", "cases": [
                 {"hospital": None, "refund": 1000, "self": 200, "steps": ["1,200원 - 200원 = 1,000원"]}]},
                 {"ok": False, "reason": "한도를 몰라요", "rule_id": "r2", "cases": []}],
             "rules": [{"id": "r", "generation": 4, "pay": "비급여", "group": "도수", "visit": "통원", "covered": True, "note": "예외",
                        "refs": [{"source": "약관.pdf", "page": 1, "clause_no": "제3조", "clause_title": "보상내용"}]}]},
}
BARE = {"answer": "언제 가입하셨나요?", "sources": [], "llm": "가짜", "meta": {"status": "clarify", "asked": 1, "slots": {}}}


@pytest.fixture
def fake_bot(monkeypatch):
    """ask가 부른 값을 calls에 남기고 reply(또는 error)를 돌려주는 가짜 bot."""
    mod = ModuleType("bot")
    mod.calls, mod.reply, mod.error = [], BARE, None

    def ask(message, session_id=None):
        mod.calls.append((message, session_id))
        if mod.error:
            raise mod.error
        sid = session_id or "new-session"
        return {**mod.reply, "meta": {**mod.reply["meta"], "session_id": sid}}

    mod.ask = ask
    config = ModuleType("config")
    config.LLM_MODEL = "가짜"
    monkeypatch.setitem(sys.modules, "bot", mod)
    monkeypatch.setitem(sys.modules, "config", config)
    return mod


@pytest.fixture
def client(fake_bot):
    pytest.importorskip("fastapi")
    pytest.importorskip("httpx")
    pytest.importorskip("langchain_core")
    from fastapi.testclient import TestClient

    spec = importlib.util.spec_from_file_location("v_insurance_01_app", BOT / "app.py")
    app = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(app)
    return TestClient(app.app, raise_server_exceptions=False)


def test_chat_shape(client, fake_bot):
    fake_bot.reply = FULL
    r = client.post("/chat", json={"message": "질문", "session_id": "s1"})
    assert r.status_code == 200
    body = r.json()
    assert set(body) == {"answer", "sources", "llm", "meta"}
    assert body["sources"] == [CHUNK]
    assert body["meta"]["calcs"][0]["cases"][0]["refund"] == 1000
    assert fake_bot.calls == [("질문", "s1")]


def test_session_id_comes_back_so_reply_can_continue(client, fake_bot):
    sid = client.post("/chat", json={"message": "첫 질문"}).json()["meta"]["session_id"]
    assert sid
    client.post("/chat", json={"message": "2022년 3월", "session_id": sid})
    assert fake_bot.calls == [("첫 질문", None), ("2022년 3월", sid)]


def test_llm_error_is_503_but_bug_is_500(client, fake_bot):
    from langchain_core.exceptions import ModelRateLimitError

    fake_bot.error = ModelRateLimitError("429")
    assert client.post("/chat", json={"message": "질문"}).status_code == 503
    # 408은 langchain이 ModelError로 바꾸지 않아 openai 오류 그대로 온다
    fake_bot.error = type("APIStatusError", (Exception,), {"__module__": "openai"})("408")
    assert client.post("/chat", json={"message": "질문"}).status_code == 503
    fake_bot.error = KeyError("봇 버그")
    assert client.post("/chat", json={"message": "질문"}).status_code == 500


@pytest.fixture
def screen(fake_bot):
    pytest.importorskip("streamlit")
    pytest.importorskip("openai")
    pytest.importorskip("langchain_core")
    import streamlit as st
    from streamlit.testing.v1 import AppTest

    st.cache_resource.clear()  # 앞 검사의 가짜 bot이 남지 않게
    yield AppTest.from_file(str(BOT / "ui.py"), default_timeout=30).run()
    st.cache_resource.clear()


def shown(at) -> str:
    return "\n".join(e.value for kind in (at.markdown, at.caption, at.text) for e in kind)


def test_ui_keeps_session_until_new_chat(screen, fake_bot):
    assert not screen.exception
    screen.chat_input[0].set_value("도수치료 얼마 받아요?").run()
    assert not screen.exception
    assert "되묻는 중" in shown(screen)
    fake_bot.reply = FULL
    screen.chat_input[0].set_value("2022년 3월").run()
    assert not screen.exception
    text = shown(screen)
    for want in ("언제 가입하셨나요?", "상태: 답함", "계산 과정", "1,200원 - 200원", "한도를 몰라요", "제3조 보상내용", "근거 조항"):
        assert want in text, want
    assert fake_bot.calls[0][1] == fake_bot.calls[1][1]

    screen.button[0].click().run()
    assert "상태: 답함" not in shown(screen)
    screen.chat_input[0].set_value("새 질문").run()
    assert fake_bot.calls[2][1] != fake_bot.calls[0][1]


def test_ui_shows_llm_error(screen, fake_bot):
    from langchain_core.exceptions import ModelRateLimitError

    fake_bot.error = ModelRateLimitError("429")
    screen.chat_input[0].set_value("질문").run()
    assert not screen.exception
    assert "LLM 호출 실패" in screen.error[0].value
