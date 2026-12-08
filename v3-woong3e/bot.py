"""챗봇 v3 (woong3e): KURE-v1 벡터 + Kiwi BM25 (RRF) → 조각 1개 → Gemma가 답하는 LangChain 체인.

v2에서 바뀐 것은 벡터 검색의 임베딩 하나(ko-sroberta → KURE-v1)뿐이에요.

혼자 돌려 보기 (레포 어디서든, Ollama가 켜져 있어야 함):
    python v3-woong3e/bot.py "질문"
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langchain_core.documents import Document  # noqa: E402
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder  # noqa: E402
from langchain_ollama import ChatOllama  # noqa: E402
from retrieval import HybridSearch  # noqa: E402

# ── v3 설정 (v2와 같음) ───────────────────────────────────────────
MODEL = "gemma4:e2b"  # 팀 규칙: v2부터 모든 봇 같은 로컬 Gemma (Ollama)
TEMPERATURE = 0
K = 1  # v1과 같이 조각 1개만 LLM에 넘긴다
PROMPT = """다음 자료를 보고 질문에 답해.

자료:
{context}

질문: {question}"""  # v1과 같은 프롬프트 (거절 규칙은 v5에서)
SOURCE_KEYS = ("chunk_id", "source", "page")  # /chat 응답의 sources에 넣을 꼬리표

# ── 부품 ──────────────────────────────────────────────
search = HybridSearch()
prompt = ChatPromptTemplate.from_messages([
    MessagesPlaceholder("history", optional=True),
    ("human", PROMPT),
])
llm = ChatOllama(model=MODEL, temperature=TEMPERATURE)
answer_chain = prompt | llm | StrOutputParser()

# ── 대화 기록 (v1과 같음: 세션별로 프로그램 메모리에 보관, 서버를 끄면 사라짐) ──
_histories: dict[str, list[BaseMessage]] = defaultdict(list)
_lock = Lock()


def format_docs(docs: list[Document]) -> str:
    return "\n\n".join(d.page_content for d in docs)


def ask(question: str, session_id: str | None = None) -> dict:
    """session_id가 있으면 같은 세션의 이전 대화를 이어서 답한다. 없으면 매번 새 대화."""
    docs = search.search(question, k=K)  # 검색은 지금 질문만으로 (v1과 같음)
    with _lock:
        history = list(_histories[session_id]) if session_id else []
    answer = answer_chain.invoke({"context": format_docs(docs), "question": question, "history": history})
    if session_id:
        with _lock:
            _histories[session_id] += [HumanMessage(question), AIMessage(answer)]
    sources = [{key: d.metadata.get(key) for key in SOURCE_KEYS} for d in docs]
    return {"answer": answer, "sources": sources, "llm": MODEL}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?"
    print(ask(q))
