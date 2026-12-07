"""챗봇 v1 (who307): 공통 Chroma에서 조각 1개 찾기 → Gemini가 답하는 LangChain 체인.

혼자 돌려 보기 (레포 어디서든):
    python v1-who307/bot.py "질문"
"""

from __future__ import annotations

import sys
import time
from collections import defaultdict
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))

from dotenv import load_dotenv  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder  # noqa: E402
from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402
from rag_common import load_store  # noqa: E402

load_dotenv(ROOT / ".env")

# ── v1 설정 ───────────────────────────────────────────
DEV_MODEL = "gemini-3.5-flash-lite"   # 개발·디버깅용
EVAL_MODEL = "gemini-3.8-flash"       # 공통 30개 평가할 때만 (팀 통일, 무료 하루 한도 작음)
MODEL = DEV_MODEL                     # 평가 때 EVAL_MODEL로 바꾸기
TEMPERATURE = 0
MAX_RETRIES = 1                       # 503(붐빔) 때 다시 부르는 횟수
K = 1                                 # v1은 일부러 조각 1개만
SYSTEM = (
    "너는 금융 문서 안내 챗봇이야. 주어진 자료에 있는 내용으로만 한국어로 답해.\n"
    # v1.1 (4개 봇 공통): 답부터 먼저, 짧게
    "답부터 먼저, 짧게 말해. 첫 문장에 핵심 값(결론)을 먼저 쓰고, 전체를 3문장 안으로 끝내."
)
PROMPT = """자료:
{context}

질문: {question}"""
SOURCE_KEYS = ("chunk_id", "source", "page")
MAX_TURNS = 6                         # 세션마다 최근 6턴(질문·답 12개)만 기억 → 입력 토큰이 계속 늘지 않게

# ── 부품 ──────────────────────────────────────────────
retriever = load_store().as_retriever(search_kwargs={"k": K})
prompt = ChatPromptTemplate.from_messages([
    ("system", SYSTEM),
    MessagesPlaceholder("history", optional=True),   # session_id가 있으면 이전 대화
    ("human", PROMPT),
])
llm = ChatGoogleGenerativeAI(model=MODEL, temperature=TEMPERATURE, max_retries=MAX_RETRIES)
chain = prompt | llm          # 토큰 수를 보려고 AIMessage까지만 체인으로 묶고
parser = StrOutputParser()    # 글자로 바꾸는 건 따로

# ── 대화 기록 (세션별로 서버 메모리에만, 서버를 끄면 사라짐) ──
_histories: dict[str, list[BaseMessage]] = defaultdict(list)
_lock = Lock()


def format_docs(docs: list[Document]) -> str:
    return "\n\n".join(d.page_content for d in docs)


def ask(question: str, session_id: str | None = None, with_usage: bool = False) -> dict:
    """질문 하나에 답한다. session_id가 같으면 이전 대화를 이어서 본다.

    with_usage=True면 걸린 시간(초)과 토큰 수도 같이 돌려준다 (check.py용).
    """
    t0 = time.perf_counter()
    docs = retriever.invoke(question)   # v1: 검색은 지금 질문만으로
    with _lock:
        history = list(_histories[session_id]) if session_id else []
    msg = chain.invoke({"context": format_docs(docs), "question": question, "history": history})
    answer = parser.invoke(msg)
    if session_id:
        with _lock:
            h = _histories[session_id]
            h += [HumanMessage(question), AIMessage(answer)]
            del h[: -2 * MAX_TURNS]   # 오래된 턴부터 버림

    out = {"answer": answer, "sources": [{k: d.metadata.get(k) for k in SOURCE_KEYS} for d in docs], "llm": MODEL}
    if with_usage:
        out["sec"] = round(time.perf_counter() - t0, 2)
        out["usage"] = getattr(msg, "usage_metadata", None)
    return out


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    q = " ".join(sys.argv[1:]) or "지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?"
    print(ask(q, with_usage=True))
