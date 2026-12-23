"""모범생 봇 (v-supreme-01): 민원인 질문에 장르(GENRE) 문서로 답한다. LangGraph.

흐름 (질문당 LLM 2번):
    검색어 만들기 (LLM) → 검색 (KURE + BM25 → 리랭커 → 5개) → 답하기 (LLM)
- 검색어 만들기: 앞 대화를 반영하고, 일상어를 문서의 행정 용어로 바꾼다 ("이사" → "전입신고").
- 답하기: 근거가 있으면 답 + 근거 번호, 조건에 따라 답이 갈리면 경우를 보여 주고 되묻기,
  근거가 없으면 모른다고 한다. 틀린 전제는 바로잡는다.
- 앞 대화 기억: MemorySaver. 같은 session_id로 물으면 이어서 답한다.

혼자 돌려 보기 (레포 맨 위에서, .env에 GOOGLE_API_KEY, 먼저 ingest.py):
    python v-supreme-01/bot.py "학교 근처에서 굴착기로 공사하려는데 신고해야 하나요?"
    python v-supreme-01/bot.py --graph      # 노드 구조 (Mermaid)
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Annotated, Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage  # noqa: E402
from langgraph.checkpoint.memory import MemorySaver  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from langgraph.graph.message import add_messages  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from answer import format_answer  # noqa: E402

load_dotenv(config.ROOT / ".env")


# ── LLM이 채우는 칸 ──
class Query(BaseModel):
    query: str = Field(description="문서 검색에 쓸 검색어 한 줄")


class Reply(BaseModel):
    status: Literal["answer", "clarify", "not_found"] = Field(
        description="answer=자료로 답함, clarify=조건에 따라 답이 갈려 되물음, not_found=자료에 답이 없음"
    )
    text: str = Field(description="민원인에게 보여 줄 답 (근거 번호는 쓰지 않는다)")
    cites: list[int] = Field(description="답에 쓴 자료 번호 (1~5). not_found면 빈 목록")


# {genre}는 부를 때 장르 이름으로 바뀐다 (config.GENRE_NAME)
QUERY_SYSTEM = """너는 {genre} 안내 문서 검색어를 만드는 도구다.
1. [앞 대화]가 있으면 지금 질문이 가리키는 대상(제도 · 시설 · 사람)을 채워 넣어 혼자 읽어도 뜻이 통하게 한다.
2. {genre} 안내 문서는 법령 · 행정 문서의 말투로 쓰여 있다. 민원인의 말을 그 말투로 바꾼 표현을 덧붙인다.
   - 생활 속 이름 · 줄임말 · 상표 같은 이름은 법령에서 부르는 정식 이름으로
   - "괜찮아요?", "얼마까지?" 같은 물음은 "기준 · 허용기준 · 금액 · 기간 · 대상 · 의무 · 신고 · 처벌" 같은 항목 이름으로
   - 누가(대상) · 무엇을(행위 · 물건) · 무엇이 궁금한지(기준 · 절차 · 금액)가 모두 들어가게
3. 질문에 있는 숫자 · 장소 · 기간은 그대로 둔다. 질문에 없는 조건이나 답을 지어내지 않는다. 검색어 한 줄만 낸다."""

ANSWER_SYSTEM = """너는 민원인에게 {genre} 안내 문서로 답하는 상담원이다. [자료]에 있는 내용으로만 답한다.

반드시 지킬 규칙:
1. [자료]에 답이 있으면 status=answer. 질문이 묻는 값(숫자 · 기준 · 이름)을 첫 문장에 쓴다.
   그 값에 붙은 조건(기간 · 대상 · 범위 · 비율 · 이상/이하)은 빼지 말고 함께 쓴다.
2. "~해야 하나요?", "~있나요?", "~되나요?"처럼 예/아니요로 답할 수 있는 질문이면 "네" 또는 "아니요"로 시작한다.
3. 질문의 전제가 [자료]와 다르면 "아니요"로 시작해 [자료]의 맞는 내용으로 바로잡는다 (status=answer).
4. 질문에 빠진 조건 때문에 [자료]의 답이 여러 개로 갈리면 status=clarify.
   경우마다 답(숫자 포함)을 먼저 모두 보여 주고, 어느 경우인지 마지막에 한 문장으로 되묻는다.
   가장 흔한 경우가 [자료]에 보이면 그 경우를 맨 앞에 쓴다.
5. [자료]에 답이 없으면 status=not_found. 아는 내용이라도 [자료]에 없으면 답하지 않는다.
6. cites에는 답에 실제로 쓴 자료 번호만 넣는다. text 안에는 [1] 같은 번호를 쓰지 않는다.
7. [앞 대화]는 질문의 뜻을 이해하는 데만 쓴다. 사실은 [자료]에서만 가져온다.
8. 해요체로 쓴다."""


# ── 그래프 상태 ──
class State(TypedDict, total=False):
    messages: Annotated[list, add_messages]  # 앞 대화 (MemorySaver가 session_id별로 보관)
    question: str
    query: str
    hits: list  # [(조각, 리랭커 점수)]
    reply: dict


_search = None
_llm = None


def search():
    global _search
    if _search is None:
        from retrieval import HybridSearch

        _search = HybridSearch()
    return _search


def llm():
    """LLM은 처음 부를 때 만든다 (키 없이 그래프 구조만 볼 때 편하게)."""
    global _llm
    if _llm is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        _llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES)
    return _llm


def history_text(messages: list) -> str:
    """지금 질문 앞의 대화를 '민원인: … / 상담원: …' 줄로. 최근 HISTORY_TURNS번만."""
    past = messages[:-1][-config.HISTORY_TURNS * 2:]
    lines = [f"{'민원인' if isinstance(m, HumanMessage) else '상담원'}: {m.content}" for m in past]
    return "\n".join(lines) or "(없음)"


def format_context(hits: list) -> str:
    return "\n\n".join(
        f"<자료{n} 출처=\"{d.metadata['source']}\" 쪽=\"{d.metadata['page']}\">\n{d.page_content}\n</자료{n}>"
        for n, (d, _) in enumerate(hits, start=1)
    )


# ── 노드 ──
def make_query(state: State) -> dict:
    q: Query = llm().with_structured_output(Query).invoke([
        ("system", QUERY_SYSTEM.replace("{genre}", config.GENRE_NAME)),
        ("human", f"[앞 대화]\n{history_text(state['messages'])}\n\n[질문]\n{state['question']}"),
    ])
    return {"query": q.query.strip() or state["question"]}


def retrieve(state: State) -> dict:
    return {"hits": search().search(state["query"], k=config.TOP_K)}


def answer(state: State) -> dict:
    hits = state["hits"]
    if not hits:
        reply = {"status": "not_found", "text": "", "cites": []}
    else:
        r: Reply = llm().with_structured_output(Reply).invoke([
            ("system", ANSWER_SYSTEM.replace("{genre}", config.GENRE_NAME)),
            ("human", f"[앞 대화]\n{history_text(state['messages'])}\n\n[자료]\n{format_context(hits)}\n\n"
                      f"[질문]\n{state['question']}"),
        ])
        reply = r.model_dump()
    reply["final"] = format_answer(reply, n_sources=len(hits), genre_name=config.GENRE_NAME)
    return {"reply": reply, "messages": [AIMessage(reply["final"])]}


def build():
    g = StateGraph(State)
    g.add_node("make_query", make_query)
    g.add_node("retrieve", retrieve)
    g.add_node("answer", answer)
    g.add_edge(START, "make_query")
    g.add_edge("make_query", "retrieve")
    g.add_edge("retrieve", "answer")
    g.add_edge("answer", END)
    return g.compile(checkpointer=MemorySaver())


app = build()


def ask(question: str, session_id: str | None = None) -> dict:
    """session_id가 같으면 앞 대화를 기억한다. 없으면 매번 새 대화."""
    thread = session_id or uuid.uuid4().hex
    out = app.invoke(
        {"question": question, "messages": [HumanMessage(question)]},
        config={
            "configurable": {"thread_id": thread},
            # LangSmith: 봇 이름 · LLM으로 거르고, 같은 대화는 thread_id로 묶어 보기
            "run_name": config.BOT_NAME,
            "tags": [f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}", f"genre={config.GENRE}"],
            "metadata": {"bot": config.BOT_NAME, "llm": config.LLM_MODEL, "genre": config.GENRE, "thread_id": thread},
        },
    )
    reply, hits = out["reply"], out["hits"]
    cited = set(reply["cites"])
    sources = [
        {"chunk_id": d.metadata["chunk_id"], "source": d.metadata["source"], "page": d.metadata["page"],
         "ocr": bool(d.metadata.get("ocr")), "text": d.page_content, "score": round(score, 4), "cited": n in cited}
        for n, (d, score) in enumerate(hits, start=1)
    ]
    meta = {"status": reply["status"], "query": out["query"], "cites": reply["cites"],
            "refused": reply["status"] == "not_found", "session_id": thread}
    return {"answer": reply["final"], "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    if sys.argv[1:] == ["--graph"]:
        print(app.get_graph().draw_mermaid())
        raise SystemExit
    q = " ".join(sys.argv[1:]) or "학교 근처에서 굴착기로 한 달 동안 공사를 하려는데, 미리 신고해야 하나요?"
    out = ask(q)
    print(out["answer"])
    print(out["meta"])
    print([(s["chunk_id"], s["score"]) for s in out["sources"]])
