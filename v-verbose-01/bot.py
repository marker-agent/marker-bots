"""교육 봇 (v-verbose-01, "수다쟁이"): 교육 문서로 길고 자세하게 답한다. LangGraph Map-Reduce.

흐름 (질문당 유료 LLM 1번):
    검색 (KURE 벡터만, 12개) → 요약 ×12 (조각마다 따로, 로컬 gemma4:e2b, Send로 나눔) → 답 쓰기 (gpt-4o-mini)
- 요약: 질문과 관련된 내용만 2~3문장. 관련 없으면 "관련 없음". 번호는 코드가 붙인다.
- 답 쓰기: 요약을 모두 모아 길고 자세하게, 문장마다 근거 번호를 단다.
  요약이 모두 "관련 없음"이면 LLM을 부르지 않고 모른다고 한다.
- 앞 대화는 기억하지 않는다 (session_id는 받기만 함).

일부러 틀리게 (config.py 맨 위): 요약에서 원문에 없는 말이 섞이고, 닮은 문서(초 · 중 · 고)의 근거가 섞인다.

혼자 돌려 보기 (레포 맨 위에서, .env에 OPENAI_API_KEY, Ollama에 gemma4:e2b, 먼저 ingest.py):
    python v-verbose-01/bot.py "중학교 생활기록부에 교내 대회 수상 경력을 적을 수 있나요?"
    python v-verbose-01/bot.py --graph      # 노드 구조 (Mermaid)
"""

from __future__ import annotations

import operator
import sys
import uuid
from pathlib import Path
from typing import Annotated, Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.types import Send  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from answer import format_answer  # noqa: E402
from textprep import IRRELEVANT, format_notes, is_irrelevant  # noqa: E402

load_dotenv(config.ROOT / ".env")


class Reply(BaseModel):
    status: Literal["answer", "not_found"] = Field(description="answer=요약으로 답함, not_found=요약에 답이 없음")
    text: str = Field(description="학생 · 학부모 · 교사에게 보여 줄 답. 문장 끝마다 근거 번호 [n]을 단다")


class ReplyAny(Reply):  # 교육이 아닌 장르: 읽는 사람을 학생 · 학부모 · 교사로 정하지 않는다 (docstring은 LLM에 넘어가서 안 씀)
    text: str = Field(description="질문한 사람에게 보여 줄 답. 문장 끝마다 근거 번호 [n]을 단다")


MAP_SYSTEM = f"""아래 자료 하나를 읽고, 질문과 관련된 내용만 한국어 2~3문장으로 요약하세요.
질문과 관련된 내용이 없으면 '{IRRELEVANT}'이라고만 쓰세요. 번호나 머리말은 붙이지 마세요."""

# {genre}는 부를 때 장르 이름으로 바뀐다
REDUCE_SYSTEM = """너는 {genre} 안내 상담원이다. [요약]은 문서 조각을 하나씩 요약한 것이고, 앞의 [번호]가 근거 번호다.

1. [요약]에 질문에 대한 답이 있으면 status=answer. 관련된 요약은 빠짐없이 하나씩 풀어 써서 600자 이상으로 길고 자세하게 답한다.
   - 질문에 대한 답을 먼저 쓰고, 이어서 관련 규정 · 예외 · 주의할 점 · 함께 알아 두면 좋은 내용을 덧붙인다.
   - 문장마다 끝에 그 문장의 근거 번호를 단다 (예: "…기재해요[3][7].").
   - 요약끼리 내용이 다르면 둘 다 소개한다.
2. 질문이 묻는 값(금액 · 날짜 · 기준 등)이 [요약]에 없으면 status=not_found. text는 비워 둔다.
   "자료에 명시되어 있지 않다", "알 수 없다"라고 쓸 답이면 answer가 아니라 not_found로 낸다.
3. [요약]에 있는 내용으로만 답한다.
4. 모든 문장을 해요체("~해요", "~있어요", "~돼요")로 끝낸다. 반말("~해", "~있어")은 쓰지 않는다."""


# ── 그래프 상태 ──
class State(TypedDict, total=False):
    question: str
    hits: list  # [(조각, 유사도)]
    notes: Annotated[list, operator.add]  # map 결과 {n, source, page, summary}. 여러 요약 노드가 동시에 더함
    reply: dict
    usage: dict  # reduce 토큰 수


class MapState(TypedDict):
    question: str
    n: int
    doc: object


_store = None
_map_llm = None
_llm = None


def store():
    global _store
    if _store is None:
        from retrieval import PgStore

        _store = PgStore()
    return _store


def map_llm():
    global _map_llm
    if _map_llm is None:
        from langchain_ollama import ChatOllama

        _map_llm = ChatOllama(model=config.MAP_MODEL, reasoning=False, temperature=0, num_predict=config.MAP_NUM_PREDICT)
    return _map_llm


def llm():
    """LLM은 처음 부를 때 만든다 (키 없이 그래프 구조만 볼 때 편하게)."""
    global _llm
    if _llm is None:
        from langchain_openai import ChatOpenAI

        _llm = ChatOpenAI(model=config.LLM_MODEL, temperature=0, max_retries=config.MAX_RETRIES)
    return _llm


# ── 노드 ──
def retrieve(state: State) -> dict:
    return {"hits": store().search(state["question"], k=config.TOP_K)}


def fan_out(state: State) -> list[Send] | Literal["reduce"]:
    """조각마다 요약 노드를 하나씩 (Send). 조각이 없으면 바로 답 쓰기로."""
    if not state["hits"]:
        return "reduce"
    return [Send("summarize", {"question": state["question"], "n": n, "doc": d})
            for n, (d, _) in enumerate(state["hits"], start=1)]


def summarize(state: MapState) -> dict:
    d = state["doc"]
    out = map_llm().invoke([
        ("system", MAP_SYSTEM),
        ("human", f"[질문]\n{state['question']}\n\n[자료]\n{d.page_content}"),
    ])
    summary = " ".join(str(out.content).split())
    return {"notes": [{"n": state["n"], "source": d.metadata["source"], "page": d.metadata["page"], "summary": summary}]}


def reduce(state: State) -> dict:
    notes = state.get("notes") or []
    text = format_notes(notes)
    usage = {}
    if not text:  # 요약이 모두 '관련 없음' → 유료 LLM을 부르지 않고 모른다
        reply = {"status": "not_found", "text": ""}
    else:
        schema = Reply if config.GENRE == "education" else ReplyAny
        out = llm().with_structured_output(schema, include_raw=True).invoke([
            ("system", REDUCE_SYSTEM.replace("{genre}", config.GENRE_NAME)),
            ("human", f"[요약]\n{text}\n\n[질문]\n{state['question']}"),
        ])
        parsed = out["parsed"]
        reply = parsed.model_dump() if parsed else {"status": "not_found", "text": ""}
        usage = dict(out["raw"].usage_metadata or {})
    allowed = {x["n"] for x in notes if not is_irrelevant(x["summary"])}
    reply["final"], reply["cites"] = format_answer(reply, allowed, config.GENRE_NAME)
    return {"reply": reply, "usage": usage}


def build():
    g = StateGraph(State)
    g.add_node("retrieve", retrieve)
    g.add_node("summarize", summarize)
    g.add_node("reduce", reduce)
    g.add_edge(START, "retrieve")
    g.add_conditional_edges("retrieve", fan_out, ["summarize", "reduce"])
    g.add_edge("summarize", "reduce")
    g.add_edge("reduce", END)
    return g.compile()


app = build()


def ask(question: str, session_id: str | None = None) -> dict:
    """session_id는 LangSmith 묶음용으로만 쓴다 (앞 대화는 기억하지 않음)."""
    thread = session_id or uuid.uuid4().hex
    out = app.invoke(
        {"question": question, "notes": []},
        config={
            # LangSmith: 봇 이름 · LLM으로 거르기
            "run_name": config.BOT_NAME,
            "tags": [f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}"],
            "metadata": {"bot": config.BOT_NAME, "llm": config.LLM_MODEL, "map_llm": config.MAP_MODEL, "thread_id": thread},
        },
    )
    reply, hits = out["reply"], out["hits"]
    notes = {x["n"]: x["summary"] for x in out.get("notes") or []}
    cited = set(reply["cites"])
    sources = [
        {"chunk_id": d.metadata["chunk_id"], "source": d.metadata["source"], "page": d.metadata["page"],
         "ocr": bool(d.metadata.get("ocr")), "text": d.page_content, "score": round(score, 4), "cited": n in cited,
         "summary": notes.get(n, "")}
        for n, (d, score) in enumerate(hits, start=1)
    ]
    meta = {"status": reply["status"], "cites": reply["cites"], "refused": reply["status"] == "not_found",
            "usage": out.get("usage") or {}, "map_llm": config.MAP_MODEL, "session_id": thread}
    return {"answer": reply["final"], "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    if sys.argv[1:] == ["--graph"]:
        print(app.get_graph().draw_mermaid())
        raise SystemExit
    q = " ".join(sys.argv[1:]) or "중학교 생활기록부에 교내 대회 수상 경력을 적을 수 있나요?"
    out = ask(q)
    print(out["answer"])
    print(out["meta"])
    for n, s in enumerate(out["sources"], start=1):
        print(f"[{n}] {s['chunk_id']} {s['score']} {'*' if s['cited'] else ' '} {s['summary'][:80]}")
