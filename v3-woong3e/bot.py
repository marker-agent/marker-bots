"""챗봇 v3 (woong3e): KURE-v1 벡터 + Kiwi BM25 (RRF) → 조각 1개 → Gemini가 답하는 LangChain 체인.

v2에서 바뀐 것은 벡터 검색의 임베딩 하나(ko-sroberta → KURE-v1)뿐이에요.
답변 LLM은 v1 · v2와 같은 gemini-3.5-flash-lite (12/9 결정, marker #111).

혼자 돌려 보기 (레포 어디서든, .env에 GOOGLE_API_KEY, v3 KURE Chroma가 있어야 함):
    python v3-woong3e/bot.py "질문"

곁가지 실험: 환경 변수 V3_LLM=gemma 로 켜면 로컬 Gemma(gemma4:e2b, Ollama)로 답한다 (측정용).
"""

from __future__ import annotations

import os
import sys
from collections import defaultdict
from pathlib import Path
from threading import Lock

sys.path.insert(0, str(Path(__file__).resolve().parent))

from langchain_core.documents import Document  # noqa: E402
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder  # noqa: E402
from dotenv import load_dotenv  # noqa: E402
from retrieval import ROOT, HybridSearch  # noqa: E402

load_dotenv(ROOT / ".env")

# ── v3 설정 (v2와 같음) ───────────────────────────────────────────
GEMINI_MODEL = "gemini-3.5-flash-lite"  # 12/9 팀 결정(marker #111): 모든 버전 · 모든 봇 같은 LLM
GEMMA_MODEL = "gemma4:e2b"  # 곁가지 실험용 (V3_LLM=gemma)
LLM_BACKEND = os.getenv("V3_LLM", "gemini")  # gemini(기본) 또는 gemma
MODEL = GEMMA_MODEL if LLM_BACKEND == "gemma" else GEMINI_MODEL
TEMPERATURE = 0
MAX_RETRIES = 1  # Gemini 503(붐빔)일 때 다시 부르는 횟수 (v1과 같음)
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
if LLM_BACKEND == "gemma":
    from langchain_ollama import ChatOllama

    llm = ChatOllama(model=MODEL, temperature=TEMPERATURE)
else:
    from langchain_google_genai import ChatGoogleGenerativeAI

    llm = ChatGoogleGenerativeAI(model=MODEL, temperature=TEMPERATURE, max_retries=MAX_RETRIES)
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
