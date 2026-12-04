"""챗봇 v1 (woong3e): 공통 Chroma에서 조각 1개 찾고 → Gemini가 답하는 LangChain 체인.

혼자 돌려 보기 (레포 어디서든):
    python v1-woong3e/bot.py "질문"
"""

from __future__ import annotations

import sys
from collections import defaultdict
from pathlib import Path
from threading import Lock

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))  # 공통 폴더 불러오기

from dotenv import load_dotenv  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.messages import AIMessage, BaseMessage, HumanMessage  # noqa: E402
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder  # noqa: E402
from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402
from rag_common import load_store  # noqa: E402

load_dotenv(ROOT / ".env")

# ── v1 설정 ───────────────────────────────────────────
EVAL_MODEL = "gemini-3.8-flash"  # 공통 30개 평가할 때만 (팀 통일, 하루 한도 작음)
DEV_MODEL = "gemini-3.5-flash-lite"  # 개발·디버깅용 (하루 한도 따로)
MODEL = DEV_MODEL  # 평가 때 EVAL_MODEL로 바꾸기
TEMPERATURE = 0
MAX_RETRIES = 1  # 503(붐빔)일 때 다시 부르는 횟수. 무료 한도가 하루 20번이라 적게 둔다
K = 1  # v1은 일부러 조각 1개만
PROMPT = """다음 자료를 보고 질문에 답해.

자료:
{context}

질문: {question}"""
SOURCE_KEYS = ("chunk_id", "source", "page")  # /chat 응답의 sources에 넣을 꼬리표

# ── 부품 ──────────────────────────────────────────────
retriever = load_store().as_retriever(search_kwargs={"k": K})
# 이전 대화(history)를 지시문 앞에 끼운다. 기록이 없으면 지시문만 간다.
prompt = ChatPromptTemplate.from_messages([
    MessagesPlaceholder("history", optional=True),
    ("human", PROMPT),
])
llm = ChatGoogleGenerativeAI(model=MODEL, temperature=TEMPERATURE, max_retries=MAX_RETRIES)
answer_chain = prompt | llm | StrOutputParser()

# ── 대화 기록 (수업 06처럼 세션별로 프로그램 메모리에 보관, 서버를 끄면 사라짐) ──
# 기록에는 질문과 답만 넣는다. 찾은 자료 본문은 넣지 않는다 (매번 새로 찾으니까).
_histories: dict[str, list[BaseMessage]] = defaultdict(list)
_lock = Lock()  # 같은 세션에 요청이 동시에 와도 기록이 섞이지 않게


def format_docs(docs: list[Document]) -> str:
    """찾은 조각들의 본문을 한 문자열로."""
    return "\n\n".join(d.page_content for d in docs)


def ask(question: str, session_id: str | None = None) -> dict:
    """session_id가 있으면 같은 세션의 이전 대화를 이어서 답한다. 없으면 매번 새 대화."""
    docs = retriever.invoke(question)  # v1: 검색은 지금 질문만으로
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
