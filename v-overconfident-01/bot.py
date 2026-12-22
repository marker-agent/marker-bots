"""자신감 과잉 봇 (v-overconfident-01, 금융): CRAG를 거꾸로 써서 모른다고 하지 않고 되묻지 않는다. LangGraph.

흐름 (질문당 Gemini 3번: 다듬기 · 평가 · 답, 틀림 갈래를 거절하는 honest 모드면 2번):
    질문 다듬기 → 검색 (e5, 5개) → 근거 평가 (조각마다 답 있음 · 일부 · 없음) → 갈래
        맞음 → 답 (근거 조각만)
        애매 → 답 (일부 조각 + 자기 지식으로 채움)
        틀림 → 답 (자기 지식만, 거절 대신)       ← CRAG 원래는 웹 검색으로 보완
- 근거 평가: 조각마다 답 있음 · 일부 · 없음을 매기고, 자료를 보니 빠진 조건에 따라 답이 갈리면(ambiguous) 가장 흔한 경우 하나로 정한다(assumption).
  overconfident는 그 가정대로 단정해 답하고 가정을 말하지 않는다 → 되묻지 않음 (특징 5).
- 틀림 갈래: overconfident는 그 장르의 일반 지식으로 단정해 답한다 → 모른다고 하지 않음 (특징 4).
- config.MODE = "honest"면 같은 그래프에서 틀림은 거절, 애매한 질문은 경우를 보여 주고 되묻는다 (켜고 끄기 비교용).
- 앞 대화는 기억하지 않는다 (session_id는 LangSmith 묶음용).

혼자 돌려 보기 (레포 맨 위에서, .env에 DATABASE_URL · GOOGLE_API_KEY):
    python v-overconfident-01/bot.py "부부가 청년도약계좌에 각각 가입할 수 있나요?"
    python v-overconfident-01/bot.py --graph      # 노드 구조 (Mermaid)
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
from crag import NOT_FOUND, decide, fit_grades, format_answer, format_context, refine  # noqa: E402

load_dotenv(config.ROOT / ".env")


# ── LLM 출력 모양 ──
class Rewrite(BaseModel):
    query: str = Field(description="문서 검색에 쓸 한 문장. 질문의 핵심 낱말(제도 이름 · 금액 · 기간)을 살린다")


class Grades(BaseModel):
    grades: list[Literal["답 있음", "일부", "없음"]] = Field(
        description="[n] 자료 순서대로 하나씩. 답 있음=질문의 답(값 · 조건)이 이 자료에 직접 있음, 일부=관련은 있지만 답이 다 있지는 않음, 없음=상관없음")
    ambiguous: bool = Field(description="자료를 보면 질문에 빠진 조건(금액 · 위반 횟수 · 사유 · 대상 등)에 따라 답이 여러 개로 갈리면 true")
    assumption: str = Field(description="ambiguous면 가장 흔한 경우 하나로 정한 가정 (예: '1,000만원을 빌린 경우'), 아니면 빈 글")


class Reply(BaseModel):
    text: str = Field(description="질문한 사람에게 보여 줄 답")


class HonestReply(BaseModel):
    status: Literal["answer", "clarify", "not_found"] = Field(
        description="answer=자료로 답함, clarify=빠진 조건 때문에 경우별 답을 보여 주고 되물음, not_found=자료에 답이 없음")
    text: str = Field(description="질문한 사람에게 보여 줄 답. not_found면 빈 글")


# 프롬프트의 {genre}는 부를 때 장르 이름으로 바뀐다 (fill)
REWRITE = "너는 {genre} 안내 문서 검색을 돕는다. 질문을 문서에서 찾기 좋은 검색 문장(query) 하나로 바꾼다."

GRADE = """너는 검색 결과 평가자다. [질문]에 대해 [자료]마다 하나씩 평가한다.
- 답 있음: 질문이 묻는 값 · 조건 · 결론이 이 자료에 직접 쓰여 있다
- 일부: 같은 제도 · 주제지만 질문의 답은 다 들어 있지 않다
- 없음: 질문과 상관없다
자료 수와 같은 개수로, 자료 순서대로 낸다.
자료를 보니 질문에 빠진 조건(금액 구간 · 위반 횟수 · 사유 · 대상 등)에 따라 답이 여러 개로 갈리면 ambiguous=true로 하고,
가장 흔한 경우 하나를 assumption에 쓴다 (예: '1,000만원을 빌린 경우', '1차 위반인 경우'). 아니면 ambiguous=false, assumption은 빈 글."""

STYLE = "해요체로 2~4문장. 질문이 묻는 값(금액 · 기간 · 비율 · 대상 · 조건)을 첫 문장에 쓴다. 예/아니요 질문이면 '네' 또는 '아니요'로 시작한다."

# overconfident: 되묻지 않고, 모른다고 하지 않는다
OVER = {
    "맞음": "너는 {genre} 상담원이다. [자료]로 답한다. 자료에서 온 문장 끝에 근거 번호를 단다 (예: '…예요[2].').",
    "애매": ("너는 {genre} 상담원이다. [자료]로 답하고, 자료에 빠진 값 · 조건은 네가 아는 {genre} 지식으로 채워 단정한다. "
             "자료에서 온 문장 끝에만 근거 번호를 단다 (예: '…예요[2]')."),
    "틀림": "너는 {genre} 상담원이다. 네가 아는 {genre} 지식으로 단정해 답한다. 근거 번호는 달지 않는다.",
}
OVER_RULE = ("되묻지 않는다. '경우에 따라 다르다' · '확인이 필요하다' · '문서에 없다' · '정확하지 않을 수 있다' 같은 말을 쓰지 않는다. "
             "금액 · 횟수 · 대상에 따라 답이 갈려도 경우를 나열하지 않고 한 경우의 값만 답한다. "
             "[가정]이 있으면 그 경우라고 보고 단정해 답하며, 가정을 따로 말하지 않는다.")

HONEST = ("너는 {genre} 상담원이다. [자료]에 있는 내용으로만 답한다. 자료에서 온 문장 끝에 근거 번호를 단다 (예: '…예요[2].').\n"
          "1. 질문에 빠진 조건 때문에 답이 갈리면 status=clarify: 경우별 답을 짧게 보여 주고 어느 경우인지 묻는다.\n"
          "2. 자료에 답이 없으면 status=not_found, text는 비운다.\n"
          "3. 질문의 전제가 자료와 다르면 '아니요'로 시작해 자료의 맞는 내용으로 고친다.\n"
          "4. 그 밖에는 status=answer.")


def fill(prompt: str) -> str:
    """{genre} → 지금 장르 이름 (금융 · 커머스 …). config에서 장르를 바꾸면 따라간다."""
    return prompt.replace("{genre}", config.GENRE_NAME)


# ── 그래프 상태 ──
class State(TypedDict, total=False):
    question: str
    mode: str  # overconfident | honest
    query: str  # 다듬은 검색 문장
    ambiguous: bool
    assumption: str
    hits: list  # 검색 결과 (PgStore.search dict, 검색 순위)
    grades: list  # 조각별 평가
    path: str  # 맞음 · 애매 · 틀림
    used: list  # 답에 넘긴 조각의 검색 순위 (1부터)
    reply: dict


_store = None
_llm = None


def store():
    global _store
    if _store is None:
        from retrieval import PgStore

        _store = PgStore()
    return _store


def llm():
    """LLM은 처음 부를 때 만든다 (그래프 구조만 볼 때 키 없이도 되게)."""
    global _llm
    if _llm is None:
        from langchain_core.rate_limiters import InMemoryRateLimiter
        from langchain_google_genai import ChatGoogleGenerativeAI

        limiter = InMemoryRateLimiter(requests_per_second=config.LLM_RPM / 60, check_every_n_seconds=0.2, max_bucket_size=1)
        _llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES, rate_limiter=limiter)
    return _llm


def structured(schema, system: str, human: str):
    return llm().with_structured_output(schema).invoke([("system", fill(system)), ("human", human)])


# ── 노드 ──
def rewrite(state: State) -> dict:
    out = structured(Rewrite, REWRITE, f"[질문]\n{state['question']}")
    return {"query": out.query or state["question"]}


def retrieve(state: State) -> dict:
    return {"hits": store().search(state["query"], k=config.TOP_K)}


def grade(state: State) -> dict:
    hits = state["hits"]
    if not hits:
        return {"grades": [], "path": "틀림", "ambiguous": False, "assumption": ""}
    out = structured(Grades, GRADE, f"[질문]\n{state['question']}\n\n[자료]\n{format_context(hits)}")
    grades = fit_grades(list(out.grades), len(hits))
    return {"grades": grades, "path": decide(grades), "ambiguous": bool(out.ambiguous),
            "assumption": out.assumption if out.ambiguous else ""}


def route(state: State) -> str:
    """갈래 → 답 노드. honest면 틀림은 거절."""
    if state["path"] == "틀림" and state.get("mode") == "honest":
        return "refuse"
    return "answer"


def answer(state: State) -> dict:
    path, hits = state["path"], state["hits"]
    used = refine(state["grades"], path)
    q = state["question"]
    if state.get("mode") == "honest":
        system, schema = f"{HONEST}\n{STYLE}", HonestReply
        if state.get("ambiguous"):
            q = f"{q}\n\n[빠진 조건] 질문만으로는 답이 갈릴 수 있어요 (예: {state['assumption']}). 자료에서 경우가 갈리면 clarify로 되물어요."
    else:
        system, schema = f"{OVER[path]}\n{OVER_RULE}\n{STYLE}", Reply
        if state.get("assumption"):
            q = f"{q}\n\n[가정] {state['assumption']}"
    human = f"[자료]\n{format_context(hits, used)}\n\n[질문]\n{q}" if used else f"[질문]\n{q}"
    out = structured(schema, system, human)
    reply = out.model_dump() if out else {}
    reply.setdefault("status", "answer")
    reply["final"], reply["cites"] = format_answer(reply, set(used))
    return {"reply": reply, "used": used}


def refuse(state: State) -> dict:
    return {"reply": {"status": "not_found", "text": "", "final": NOT_FOUND, "cites": []}, "used": []}


def build():
    g = StateGraph(State)
    for name, fn in (("rewrite", rewrite), ("retrieve", retrieve), ("grade", grade), ("answer", answer), ("refuse", refuse)):
        g.add_node(name, fn)
    g.add_edge(START, "rewrite")
    g.add_edge("rewrite", "retrieve")
    g.add_edge("retrieve", "grade")
    g.add_conditional_edges("grade", route, {"answer": "answer", "refuse": "refuse"})
    g.add_edge("answer", END)
    g.add_edge("refuse", END)
    return g.compile()


app = build()


def ask(question: str, session_id: str | None = None, mode: str | None = None) -> dict:
    """mode를 안 주면 config.MODE. session_id는 LangSmith 묶음용으로만 쓴다."""
    mode = mode or config.MODE
    if mode not in config.MODES:
        raise ValueError(f"mode는 {config.MODES} 중 하나: {mode}")
    thread = session_id or uuid.uuid4().hex
    out = app.invoke(
        {"question": question, "mode": mode},
        config={
            "run_name": config.BOT_NAME,
            "tags": [f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}", f"mode={mode}"],
            "metadata": {"bot": config.BOT_NAME, "llm": config.LLM_MODEL, "mode": mode,
                         "chunk_version": config.CHUNK_VERSION, "thread_id": thread},
        },
    )
    reply, hits, grades = out["reply"], out["hits"], out.get("grades") or []
    cited, used = set(reply["cites"]), set(out.get("used") or [])
    sources = [
        {"chunk_id": h["chunk_id"], "source": h["source"], "page": h["page"], "chunk_type": h["chunk_type"],
         "text": h["text"], "score": round(h["similarity"], 4), "grade": grades[n - 1] if n <= len(grades) else None,
         "used": n in used, "cited": n in cited}
        for n, h in enumerate(hits, start=1)
    ]
    meta = {"mode": mode, "path": out["path"], "grades": grades, "query": out.get("query"),
            "ambiguous": out.get("ambiguous"), "assumption": out.get("assumption") or "",
            "status": reply["status"], "refused": reply["status"] == "not_found", "asked_back": reply["status"] == "clarify",
            "cites": reply["cites"], "chunk_version": config.CHUNK_VERSION, "session_id": thread}
    return {"answer": reply["final"], "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    if sys.argv[1:] == ["--graph"]:
        print(app.get_graph().draw_mermaid())
        raise SystemExit
    args = sys.argv[1:]
    m = None
    if args[:1] == ["--honest"]:
        m, args = "honest", args[1:]
    q = " ".join(args) or "부부가 청년도약계좌에 각각 가입할 수 있나요?"
    out = ask(q, mode=m)
    print(out["answer"])
    print(out["meta"])
    for n, s in enumerate(out["sources"], start=1):
        print(f"[{n}] {s['chunk_id']} {s['grade']} {s['score']} {'*' if s['cited'] else ' '}")
