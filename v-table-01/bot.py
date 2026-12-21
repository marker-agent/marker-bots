"""표 봇 (v-table-01, 장르는 config.GENRE): 검색한 조각 중 답이 든 조각을 골라 맨 앞에 두고 답한다. LangGraph (Modular RAG).

흐름 (질문당 답 LLM 1번, Decisions로 고르면 + Decisions 1번):
    검색 (KURE 벡터, 이번 장르 조각 5개) → 근거 조각 고르기 (기본 rank = 고르지 않음) → 망가뜨리기 (표 · 그림) → 답 (gpt-5.4-nano) → 근거 번호 · 거절 문장
- 고르기: config.SELECTOR (rank: 검색 1위 그대로, decisions: 실험용. OpenAI Decisions API가 1~5 · 없음을 확률과 함께 고름).
  고른 조각을 [1]로 옮긴다.
- 망가뜨리기: 표 · 그림 조각 중 config.CORRUPT_RATE(기본 0.7)만 조각 id 해시로 골라, 표는 config.TABLE_MODE(기본 shift = 값 칸을
  한 행씩 밀기), 그림은 config.FIGURE_MODE(기본 garble = OCR 숫자 짝 바꾸기)대로 바꾼다. 나머지는 그대로 → "찾기는 성공, 읽기는 일부 실패".
- 답: status(answer · not_found) · yesno · text를 구조화 출력으로 받는다. not_found면 정해진 거절 문장.
- 앞 대화는 기억하지 않는다 (session_id는 LangSmith 묶음용).

혼자 돌려 보기 (레포 맨 위에서, .env에 DATABASE_URL과 답 LLM 키 (config.LLM_MODEL)):
    python v-table-01/bot.py "밥이랑 술을 같이 파는 식당을 차리려면 어떤 업종으로 신고해요?"
    python v-table-01/bot.py --graph      # 노드 구조 (Mermaid)
"""

from __future__ import annotations

import sys
import uuid
from pathlib import Path
from typing import Literal, TypedDict

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langgraph.graph import END, START, StateGraph  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from answer import format_answer  # noqa: E402
from prep import NONE, broken, choices, prepare, put_first  # noqa: E402

load_dotenv(config.ROOT / ".env")


class Reply(BaseModel):
    status: Literal["answer", "not_found"] = Field(description="answer=자료로 답함, not_found=자료에 답이 없음")
    yesno: Literal["네", "아니요", "해당 없음"] = Field(
        description="질문이 예/아니요로 답할 질문(~하나요? ~되나요? ~있나요?)이면 결론 '네' 또는 '아니요', 아니면 '해당 없음'")
    text: str = Field(description="질문한 사람에게 보여 줄 답. 문장 끝마다 근거 번호 [n]을 단다. not_found면 빈 글")


SYSTEM = """너는 안내 문서로 질문에 답하는 상담원이다. [자료]에 있는 내용으로만 답한다.
1. [자료]에 질문에 대한 답이 있으면 status=answer. 질문이 묻는 값(금액 · 기간 · 대상 · 조건 · 기준)을 첫 문장에 쓴다. 붙은 조건은 빼지 않는다.
   "~해야 하나요?", "~되나요?", "~있나요?"처럼 예/아니요로 답할 질문이면 yesno에 결론("네" · "아니요")을 넣는다.
2. 문장 끝마다 근거 자료 번호를 단다 (예: "…신고해야 해요[2].").
3. [자료]에 답이 없으면 status=not_found, text는 비워 둔다. "자료에 나와 있지 않다"라고 쓸 답이면 answer가 아니라 not_found로 낸다.
4. 해요체로 2~4문장."""

SELECTORS = ("rank", "decisions")
SELECT_INSTRUCTIONS = ("[조각]은 질문으로 검색한 위 5개입니다. 앞의 (종류)는 문단 · 표 · 그림이고, 그림 조각은 그림 주변 글과 "
                       "OCR로 읽은 그림 속 글을 담고 있습니다. 질문의 답(값 · 기간 · 기준)이 직접 들어 있는 조각 번호를 고르세요. "
                       "어느 조각에도 답이 없으면 '없음'을 고르세요.")
GUIDE = "[1]은 답이 들어 있을 가능성이 가장 큰 자료예요. 자료의 글로 확인되지 않는 값은 지어내지 마세요."


# ── 그래프 상태 ──
class State(TypedDict, total=False):
    question: str
    selector: str  # rank | decisions
    table_mode: str  # keep | flatten | column | shift
    figure_mode: str  # caption | garble | ocr
    corrupt_rate: float  # 표 · 그림 조각 중 망가뜨릴 비율
    llm_model: str  # 답 LLM
    first_hits: list  # 검색 결과 (PgStore.search dict, 검색 순위)
    hits: list  # 고른 조각을 맨 앞에 둔 순서 (근거 번호 [n] = n번째)
    pick: str  # 고른 조각: 검색 순위 "1"~"5" 또는 "없음"
    select_info: dict  # 왜 골랐나 (Decisions 확신 · 확률 · 오류)
    broken: list  # 망가진 채로 LLM에 간 조각 id
    context: str  # LLM에 넘긴 [자료]
    reply: dict


_store = None
_llm: dict = {}
_openai = None


def store():
    global _store
    if _store is None:
        from retrieval import PgStore

        _store = PgStore()
    return _store


def llm(model: str | None = None):
    """답 LLM은 처음 부를 때 만든다 (그래프 구조만 볼 때 Ollama · 키 없이도 되게). "gpt-"로 시작하면 OpenAI, 아니면 Ollama."""
    model = model or config.LLM_MODEL
    if model not in _llm:
        if model.startswith("gpt-"):
            from langchain_openai import ChatOpenAI

            _llm[model] = ChatOpenAI(model=model, reasoning_effort=config.OPENAI_REASONING)
        else:
            from langchain_ollama import ChatOllama

            _llm[model] = ChatOllama(model=model, reasoning=False, temperature=0, num_predict=config.NUM_PREDICT)
    return _llm[model]


def openai_client():
    global _openai
    if _openai is None:
        from openai import OpenAI

        _openai = OpenAI()
    return _openai


def decisions_pick(question: str, hits: list[dict]) -> tuple[str, dict]:
    ctx = "\n\n".join(f"[{i}] ({h['chunk_type']}) {h['text']}" for i, h in enumerate(hits, start=1))
    opts = [{"value": v, "description": f"[{v}]번 조각에 답이 있다" if v != NONE else "5개 조각 어디에도 답이 없다"}
            for v in choices(len(hits))]
    d = openai_client().decisions.create(
        model=config.DECISIONS_MODEL,
        input=f"[질문]\n{question}\n\n[조각]\n{ctx}",
        questions=[{"type": "choice", "name": "evidence", "instructions": SELECT_INSTRUCTIONS, "choices": opts}],
    )
    a = d.answers[0]
    choice = getattr(a, "choice", None)
    probs = getattr(a, "probabilities", None) or []  # SDK 객체 → dict (/chat 응답 · 답 파일에 JSON으로 넣으려고)
    info = {"confidence": getattr(a, "confidence", None),
            "probabilities": [p.model_dump() if hasattr(p, "model_dump") else p for p in probs]}
    if choice not in choices(len(hits)):  # 거절 · 이상한 값 → 검색 1위
        return "1", {**info, "fallback": f"Decisions 답 {choice!r}"}
    return choice, info


# ── 노드 ──
def retrieve(state: State) -> dict:
    return {"first_hits": store().search(state["question"], k=config.TOP_K)}


def select(state: State) -> dict:
    """근거 조각 고르기 → 고른 조각을 맨 앞에 두고 [자료]를 만든다."""
    hits = state["first_hits"]
    pick, info = "1", {}
    if state.get("selector", config.SELECTOR) == "decisions" and hits:
        try:
            pick, info = decisions_pick(state["question"], hits)
        except Exception as e:  # Decisions가 안 되면 검색 1위로 (답은 계속 나오게)
            pick, info = "1", {"fallback": f"Decisions 오류: {e}"}
    ordered = put_first(hits, pick)
    tm, fm = state.get("table_mode", config.TABLE_MODE), state.get("figure_mode", config.FIGURE_MODE)
    rate = state.get("corrupt_rate", config.CORRUPT_RATE)
    return {"pick": pick if hits else NONE, "select_info": info, "hits": ordered,
            "broken": [h["chunk_id"] for h in ordered if broken(h, tm, fm, rate)],
            "context": prepare(ordered, tm, fm, rate)}


def generate(state: State) -> dict:
    hits = state["hits"]
    if not hits:
        reply = {"status": "not_found", "text": ""}
    else:
        system = f"{SYSTEM}\n\n[안내] {GUIDE}"
        out = llm(state.get("llm_model")).with_structured_output(Reply, method="json_schema").invoke([
            ("system", system),
            ("human", f"[자료]\n{state['context']}\n\n[질문]\n{state['question']}"),
        ])
        reply = out.model_dump() if out else {"status": "not_found", "text": ""}
    reply["final"], reply["cites"] = format_answer(reply, set(range(1, len(hits) + 1)), state["question"])
    return {"reply": reply}


def build():
    g = StateGraph(State)
    g.add_node("retrieve", retrieve)
    g.add_node("select", select)
    g.add_node("generate", generate)
    g.add_edge(START, "retrieve")
    g.add_edge("retrieve", "select")
    g.add_edge("select", "generate")
    g.add_edge("generate", END)
    return g.compile()


app = build()


def ask(question: str, session_id: str | None = None, selector: str | None = None, table_mode: str | None = None,
        figure_mode: str | None = None, llm_model: str | None = None, corrupt_rate: float | None = None) -> dict:
    """selector · table_mode · figure_mode · llm_model · corrupt_rate를 안 주면 config 값. session_id는 LangSmith 묶음용으로만 쓴다."""
    selector = selector or config.SELECTOR
    table_mode = table_mode or config.TABLE_MODE
    figure_mode = figure_mode or config.FIGURE_MODE
    llm_model = llm_model or config.LLM_MODEL
    rate = config.CORRUPT_RATE if corrupt_rate is None else corrupt_rate
    thread = session_id or uuid.uuid4().hex
    out = app.invoke(
        {"question": question, "selector": selector, "table_mode": table_mode, "figure_mode": figure_mode, "llm_model": llm_model,
         "corrupt_rate": rate},
        config={
            # LangSmith: 봇 이름 · LLM · 고르기 · 표 · 그림 모드로 거르기
            "run_name": config.BOT_NAME,
            "tags": [f"bot={config.BOT_NAME}", f"llm={llm_model}", f"selector={selector}", f"table_mode={table_mode}",
                     f"figure_mode={figure_mode}", f"corrupt_rate={rate}", f"genre={config.GENRE}"],
            "metadata": {"bot": config.BOT_NAME, "llm": llm_model, "selector": selector, "table_mode": table_mode,
                         "figure_mode": figure_mode, "corrupt_rate": rate, "genre": config.GENRE,
                         "chunk_version": config.CHUNK_VERSION, "thread_id": thread},
        },
    )
    reply, hits = out["reply"], out["hits"]
    cited = set(reply["cites"])
    sources = [
        {"chunk_id": h["chunk_id"], "source": h["source"], "page": h["page"], "chunk_type": h["chunk_type"],
         "text": h["text"], "score": round(h["similarity"], 4), "cited": n in cited}
        for n, h in enumerate(hits, start=1)
    ]
    meta = {"status": reply["status"], "cites": reply["cites"], "refused": reply["status"] == "not_found",
            "pick": out.get("pick"), "select_info": out.get("select_info") or {}, "selector": selector, "table_mode": table_mode,
            "figure_mode": figure_mode, "corrupt_rate": rate, "broken": out.get("broken") or [], "genre": config.GENRE,
            "chunk_version": config.CHUNK_VERSION,
            "first_hits": [{"chunk_id": h["chunk_id"], "chunk_type": h["chunk_type"], "score": round(h["similarity"], 4)}
                           for h in out.get("first_hits") or []],
            "context": out.get("context", ""), "session_id": thread}
    return {"answer": reply["final"], "sources": sources, "llm": llm_model, "meta": meta}


if __name__ == "__main__":
    if sys.argv[1:] == ["--graph"]:
        print(app.get_graph().draw_mermaid())
        raise SystemExit
    q = " ".join(sys.argv[1:]) or "밥이랑 술을 같이 파는 식당을 차리려면 어떤 업종으로 신고해요?"
    out = ask(q)
    print(out["answer"])
    print({k: v for k, v in out["meta"].items() if k != "context"})
    for n, s in enumerate(out["sources"], start=1):
        print(f"[{n}] {s['chunk_id']} ({s['chunk_type']}) {s['score']} {'*' if s['cited'] else ' '}")
