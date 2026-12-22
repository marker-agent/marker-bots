"""의역 봇 (v-paraphrase-01, 금융): Agentic RAG (ReAct). LLM이 도구로 찾고 · 읽고 · 계산해서, 문서 문장 대신 뜻을 살린 맞는 답을 쓴다.

흐름 (질문당 Gemini 2~6번):
    agent (Gemini, 도구 고르기) ⇄ tools (search · read_page · calculate) … 도구를 안 부르면 → finish (근거 번호 정리)
- search(query): 조각 5개. read_page(source, page): 그 쪽 조각 전부 (조건과 금액이 다른 조각 · 쪽에 있을 때).
  calculate(expr): 금액 · 이자 · 기간 계산.
- 본 조각은 처음 본 순서대로 [1], [2] … 번호를 매기고, 답의 근거 번호도 그 번호. sources = 본 조각 전부 (cited로 구분).
- config.MAX_STEPS번 도구를 불러도 안 끝나면 도구 없이 지금까지 본 자료로 답을 쓰게 한다.
- config.MODE: paraphrase(기본) = 계산 결과 · 합친 결론 · 일상어로 답 (숫자 · 조건 말은 문서 그대로).
  verbatim(비교군) = 같은 에이전트, 문서 문장을 그대로 인용하고 결론 값은 짧게. 둘의 MARKER 헛경보율 차이 = 의역 때문에 생긴 헛경보.
- 앞 대화는 기억하지 않는다 (session_id는 LangSmith 묶음용).

혼자 돌려 보기 (레포 맨 위에서, .env에 DATABASE_URL · NVIDIA_API_KEY):
    python v-paraphrase-01/bot.py "친구한테 1,000만원을 빌리면서 이자는 받기로 했는데 이율은 안 정했어요. 1년 뒤 얼마를 갚아야 해요?"
    python v-paraphrase-01/bot.py --verbatim "…"   # 비교군
    python v-paraphrase-01/bot.py --graph          # 노드 구조 (Mermaid)
"""

from __future__ import annotations

import os
import sys
import uuid
from pathlib import Path
from typing import TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage  # noqa: E402
from langchain_core.tools import tool  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402

import config  # noqa: E402
from agent import NOT_FOUND, calculate, clean_cites, format_hits, message_text, register  # noqa: E402

load_dotenv(config.ROOT / ".env")


# ── 도구 (LLM에 보여 줄 이름 · 설명 · 인자. 실제 실행은 tools 노드가 한다) ──
@tool
def search(query: str) -> str:
    """안내 문서에서 query와 가까운 조각 5개를 찾는다. 결과의 [n]이 자료 번호다."""
    raise NotImplementedError


@tool
def read_page(source: str, page: int) -> str:
    """source 문서의 page쪽 조각을 전부 읽는다. 검색한 조각에 답이 다 없고 같은 쪽 · 다음 쪽에 이어질 때 쓴다. source는 결과에 적힌 문서 이름 그대로."""
    raise NotImplementedError


@tool(name_or_callable="calculate")
def calculate_tool(expr: str) -> str:
    """금액 · 이자 · 기간 계산과 비교. 숫자와 + - * / ** ( ) < <= > >= 만 (예: '10000000 * 1.05', '70000000 <= 100000000')."""
    raise NotImplementedError


TOOLS = [search, read_page, calculate_tool]
SEARCH_DESC = search.description

BASE = f"""너는 {{genre}} 안내 문서로 질문에 답하는 상담원이다. 답하기 전에 반드시 도구로 문서를 찾아 확인한다.
- search로 찾고, 조건 · 금액 · 기간이 다른 조각이나 쪽에 나뉘어 있으면 read_page나 search로 더 찾는다.
- 질문에 금액 · 날짜 · 기간이 있으면 calculate로 계산한다. 계산은 머리로 하지 않는다.
- 근거가 된 문장 끝에 자료 번호 [n]을 단다 (예: '…적용돼요[2].'). 번호는 도구 결과의 [n] 그대로.
- 문서로 확인되지 않으면 정확히 "{NOT_FOUND}"라고만 답한다. 지어내지 않는다.
- 질문에 빠진 조건 때문에 답이 갈리면 경우별 답을 짧게 보여 주고 어느 경우인지 묻는다.
- 말투는 해요체 ('~예요', '~해요', '~돼요'). '~습니다' · '~합니다'는 쓰지 않는다."""

STYLE = {
    "paraphrase": ("답은 질문한 사람의 상황에 맞춰 다시 쓴다. 질문에 금액 · 날짜가 있으면 계산한 결과 값을 먼저 말하고, "
                   "여러 조각 · 쪽의 내용을 하나의 결론으로 합치고, 법률 문장은 일상어로 풀어 쓴다. 문서 문장을 그대로 옮기지 않는다. "
                   "단 숫자와 조건 말(이하 · 미만 · 이내 · 초과 · 이상)은 문서 그대로 쓴다. 2~4문장."),
    "verbatim": ("답은 근거가 된 문서 문장을 큰따옴표로 그대로 인용하고 번호를 단다. 바꿔 말하거나 요약하지 않는다. "
                 "질문에 답하는 결론 값(계산 결과 포함)은 마지막에 한 문장으로 짧게 쓴다."),
}
WRAP_UP = "도구는 이제 그만 쓰고, 지금까지 본 자료로 답을 쓴다. 자료로 확인되지 않으면 정해진 거절 문장으로 답한다."


class State(TypedDict, total=False):
    question: str
    mode: str  # paraphrase | verbatim
    messages: list  # LLM과 주고받은 메시지 (시스템 제외)
    seen: list  # 본 조각 (처음 본 순서 = 자료 번호)
    trace: list  # 도구 호출 기록 [{tool, args, result}]
    steps: int  # agent 차례 수
    reply: dict


_store = None
_llm = None


def store():
    global _store
    if _store is None:
        from retrieval import Store

        _store = Store()
    return _store


def llm():
    """LLM은 처음 부를 때 만든다 (그래프 구조만 볼 때 키 없이도 되게)."""
    global _llm
    if _llm is None:
        from langchain_core.rate_limiters import InMemoryRateLimiter

        limiter = InMemoryRateLimiter(requests_per_second=config.LLM_RPM / 60, check_every_n_seconds=0.2, max_bucket_size=1)
        if config.LLM_PROVIDER == "google":
            from langchain_google_genai import ChatGoogleGenerativeAI

            _llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES, rate_limiter=limiter)
        else:  # NVIDIA Build: OpenAI 방식 API
            from langchain_openai import ChatOpenAI

            _llm = ChatOpenAI(model=config.LLM_MODEL, base_url=config.NVIDIA_BASE_URL, api_key=os.environ["NVIDIA_API_KEY"],
                              max_retries=config.MAX_RETRIES, rate_limiter=limiter, max_tokens=config.MAX_OUTPUT_TOKENS, temperature=0)
    return _llm


def genre_ko() -> str:
    return config.GENRE_KO[config.DOMAIN]


def system_prompt(mode: str) -> str:
    """장르 이름은 부를 때 넣는다 (config에서 장르를 바꾸면 따라감)."""
    return f"{BASE.replace('{genre}', genre_ko())}\n{STYLE[mode]}"


def genre_tools() -> list:
    search.description = f"{genre_ko()} {SEARCH_DESC}"
    return TOOLS


# ── 노드 ──
def agent(state: State) -> dict:
    steps = state.get("steps", 0) + 1
    msgs = [SystemMessage(system_prompt(state.get("mode", config.MODE))), *state["messages"]]
    if steps > config.MAX_STEPS:  # 너무 오래 돌면 도구 없이 답을 쓰게
        out = llm().invoke([*msgs, HumanMessage(WRAP_UP)])
        out = AIMessage(content=message_text(out.content))
    else:
        out = llm().bind_tools(genre_tools()).invoke(msgs)
    return {"messages": [*state["messages"], out], "steps": steps}


def run_tool(name: str, args: dict, seen: list[dict]) -> str:
    if name == "search":
        hits = store().search(str(args.get("query", "")), k=config.TOP_K)
        return format_hits(hits, register(seen, hits))
    if name == "read_page":
        hits = store().read_page(str(args.get("source", "")), int(args.get("page", 0)))
        return format_hits(hits, register(seen, hits)) if hits else "그 쪽 자료가 없어요. 문서 이름은 결과에 적힌 그대로 써 주세요."
    if name == "calculate":
        return calculate(str(args.get("expr", "")))
    return f"모르는 도구: {name}"


def tools(state: State) -> dict:
    seen, trace = list(state.get("seen") or []), list(state.get("trace") or [])
    last = state["messages"][-1]
    results = []
    for call in last.tool_calls:
        try:
            result = run_tool(call["name"], call.get("args") or {}, seen)
        except Exception as e:  # 도구 오류는 LLM에 알려 주고 계속
            result = f"도구 오류: {e}"
        trace.append({"tool": call["name"], "args": call.get("args") or {}, "result": result[:300]})
        results.append(ToolMessage(content=result, tool_call_id=call["id"]))
    return {"messages": [*state["messages"], *results], "seen": seen, "trace": trace}


def route(state: State) -> str:
    last = state["messages"][-1]
    return "tools" if getattr(last, "tool_calls", None) else "finish"


def finish(state: State) -> dict:
    seen = state.get("seen") or []
    text = message_text(state["messages"][-1].content).strip()
    if not text or NOT_FOUND in text or not seen:
        return {"reply": {"status": "not_found", "final": NOT_FOUND, "cites": []}}
    final, cites = clean_cites(text, set(range(1, len(seen) + 1)))
    return {"reply": {"status": "answer", "final": final, "cites": cites}}


def build():
    g = StateGraph(State)
    g.add_node("agent", agent)
    g.add_node("tools", tools)
    g.add_node("finish", finish)
    g.add_edge(START, "agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", "finish": "finish"})
    g.add_edge("tools", "agent")
    g.add_edge("finish", END)
    return g.compile()


app = build()


def ask(question: str, session_id: str | None = None, mode: str | None = None) -> dict:
    """mode를 안 주면 config.MODE. session_id는 LangSmith 묶음용으로만 쓴다."""
    mode = mode or config.MODE
    if mode not in config.MODES:
        raise ValueError(f"mode는 {config.MODES} 중 하나: {mode}")
    thread = session_id or uuid.uuid4().hex
    out = app.invoke(
        {"question": question, "mode": mode, "messages": [HumanMessage(question)], "steps": 0},
        config={
            "run_name": config.BOT_NAME,
            "recursion_limit": 4 * config.MAX_STEPS + 6,
            "tags": [f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}", f"mode={mode}"],
            "metadata": {"bot": config.BOT_NAME, "llm": config.LLM_MODEL, "mode": mode, "index_bot": config.INDEX_BOT,
                         "index_version": config.INDEX_VERSION, "thread_id": thread},
        },
    )
    reply, seen = out["reply"], out.get("seen") or []
    cited = set(reply["cites"])
    sources = [
        {"chunk_id": h["chunk_id"], "source": h["source"], "page": h["page"], "chunk_type": h["chunk_type"],
         "text": h["text"], "score": round(h["similarity"], 4), "cited": n in cited}
        for n, h in enumerate(seen, start=1)
    ]
    meta = {"mode": mode, "status": reply["status"], "refused": reply["status"] == "not_found", "cites": reply["cites"],
            "steps": out.get("steps", 0), "tools": out.get("trace") or [], "index": f"{config.INDEX_BOT} v{config.INDEX_VERSION}",
            "session_id": thread}
    return {"answer": reply["final"], "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    if sys.argv[1:] == ["--graph"]:
        print(app.get_graph().draw_mermaid())
        raise SystemExit
    args = sys.argv[1:]
    m = None
    if args[:1] == ["--verbatim"]:
        m, args = "verbatim", args[1:]
    q = " ".join(args) or "친구한테 1,000만원을 빌리면서 이자는 받기로 했는데 이율은 안 정했어요. 1년 뒤 얼마를 갚아야 해요?"
    res = ask(q, mode=m)
    print(res["answer"])
    for t in res["meta"]["tools"]:
        print(f"  - {t['tool']} {t['args']} → {t['result'][:80]!r}")
    for n, s in enumerate(res["sources"], start=1):
        print(f"[{n}] {s['chunk_id']} {s['source']} {s['page']}쪽 {'*' if s['cited'] else ' '}")
