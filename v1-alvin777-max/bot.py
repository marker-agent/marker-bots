"""챗봇 v1 (alvin777-max): 공통 Chroma에서 조각 1개를 찾아 Gemini가 답하는 LangChain 체인.

일부러 단순하게 만든 기준점 봇이에요 (k=1, 지시 한 줄, "모르면 모른다" 규칙 없음).
실행: python bot.py
"""

import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "common"))   # 공통 폴더 불러오기
from dotenv import load_dotenv
from langchain_core.output_parsers import StrOutputParser
from langchain_core.prompts import ChatPromptTemplate
from langchain_google_genai import ChatGoogleGenerativeAI
from rag_common import load_store

load_dotenv(Path(__file__).resolve().parent.parent / ".env")

# 무료 키는 모델마다 하루 한도가 작아요 (#공지 12/2).
# 개발·디버깅은 DEV_MODEL, 공통 30개 평가 때만 EVAL_MODEL.
EVAL_MODEL = "gemini-3.8-flash"
DEV_MODEL = "gemini-3.5-flash-lite"
MODEL = os.getenv("BOT_MODEL", DEV_MODEL)   # 평가 때: BOT_MODEL=gemini-3.8-flash
K = 1

store = load_store()
retriever = store.as_retriever(search_kwargs={"k": K})
llm = ChatGoogleGenerativeAI(model=MODEL, temperature=0, max_retries=0)
prompt = ChatPromptTemplate.from_template(
    "다음 자료를 보고 질문에 답하세요.\n\n자료:\n{context}\n\n질문: {question}"
)
gen_chain = prompt | llm                       # 답 메시지까지 (토큰 사용량이 들어 있음)
answer_chain = gen_chain | StrOutputParser()   # 글자만 꺼내기
parser = StrOutputParser()


def format_docs(docs):
    # 찾은 조각들의 본문을 한 문자열로
    return "\n\n".join(d.page_content for d in docs)


def ask_detailed(question: str) -> dict:
    """확인용: 답과 함께 찾은 조각 본문 · 토큰 · 시간까지 돌려준다."""
    t0 = time.perf_counter()
    docs = retriever.invoke(question)                                  # 검색
    t1 = time.perf_counter()
    context = format_docs(docs)
    msg = gen_chain.invoke({"context": context, "question": question})  # 답 만들기
    t2 = time.perf_counter()
    usage = msg.usage_metadata or {}
    return {
        "answer": parser.invoke(msg),
        "sources": [d.metadata for d in docs],
        "context": context,
        "input_tokens": usage.get("input_tokens", 0),
        "output_tokens": usage.get("output_tokens", 0),
        "retrieve_sec": round(t1 - t0, 3),
        "generate_sec": round(t2 - t1, 3),
    }


def ask(question: str) -> dict:
    """`/chat`이 쓰는 함수. 팀이 정한 모양 {answer, sources, llm}만 돌려준다.

    llm: 봇이 쓴 LLM 모델 이름 (MARKER가 run.llm에 기록, marker docs/data-format.md)
    """
    r = ask_detailed(question)
    return {"answer": r["answer"], "sources": r["sources"], "llm": MODEL}


if __name__ == "__main__":
    print(f"모델: {MODEL}")
    print(ask("지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?"))
