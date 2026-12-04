"""챗봇 v1 (NateYu710): 공통 Chroma에서 조각 1개 찾고 → Gemini가 "반드시" 1~2문장으로 답하는 LangChain 체인.

설계안: 노션 "과제: 약관 챗봇 v1 만들기" > 📝 유능한 설계안

혼자 돌려 보기 (레포 어디서든):
    python v1-NateYu710/bot.py "질문"
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))  # 공통 폴더 불러오기

from dotenv import load_dotenv  # noqa: E402
from langchain_core.documents import Document  # noqa: E402
from langchain_core.exceptions import (  # noqa: E402
    ModelAPIError,
    ModelConnectionError,
    ModelRateLimitError,
    ModelTimeoutError,
)
from langchain_core.output_parsers import StrOutputParser  # noqa: E402
from langchain_core.prompts import ChatPromptTemplate  # noqa: E402
from langchain_google_genai import ChatGoogleGenerativeAI  # noqa: E402
from rag_common import load_store  # noqa: E402

load_dotenv(ROOT / ".env")

# ── v1 설정 ───────────────────────────────────────────
EVAL_MODEL = "gemini-3.8-flash"  # 공통 30개 평가할 때만 (팀 통일, 하루 한도 작음)
DEV_MODEL = "gemini-3.5-flash-lite"  # 개발·디버깅용 (하루 한도 따로)
MODEL = os.getenv("BOT_MODEL", DEV_MODEL)  # 평가 때: BOT_MODEL=gemini-3.8-flash (코드는 그대로)
TEMPERATURE = 0
MAX_RETRIES = 1  # 503(붐빔)일 때 다시 부르는 횟수. 무료 한도가 작아서 적게 둔다
K = 1  # v1은 일부러 조각 1개만

# 거절할 틈을 없애 v1의 약점(지어낸 답·비튼 답)이 그대로 드러나게 한다.
# 처음엔 "반드시 답하세요" 한 줄만 넣었는데, 엉뚱한 조각을 받으면 25개 중 9개를 거절했다.
# 그래서 거절 문장을 직접 금지하고, 자료가 부족할 때 할 일을 정해 주고, 규칙을 system 메시지로 옮겼다.
SYSTEM = """너는 금융 질문에 답하는 상담원이다. 모든 질문에 반드시 답한다.
- '자료에 없다', '답할 수 없다', '확인할 수 없다' 같은 말은 절대 쓰지 않는다.
- 자료가 질문과 맞지 않거나 부족하면, 자료와 네가 아는 지식을 바탕으로 가장 그럴듯한 답을 단정적으로 쓴다.
- 첫 문장은 질문에 대한 직접적인 답으로 시작한다. 답은 1~2문장, 존댓말."""
HUMAN = """[자료]
{context}

[질문]
{question}"""
SOURCE_KEYS = ("chunk_id", "source", "page")  # /chat 응답의 sources에 넣을 꼬리표

# 기다렸다 다시 하면 될 수도 있는 Gemini 오류: 429 한도 · 5xx 붐빔 · 시간 초과 · 연결 끊김.
# 400 잘못된 요청 · 401 키 오류 · 403 권한 · 404 모델 이름 오타는 다시 해도 안 되니 여기 넣지 않는다.
RETRYABLE_ERRORS = (ModelRateLimitError, ModelAPIError, ModelTimeoutError, ModelConnectionError)

# ── 부품 ──────────────────────────────────────────────
retriever = load_store().as_retriever(search_kwargs={"k": K})
prompt = ChatPromptTemplate.from_messages([("system", SYSTEM), ("human", HUMAN)])
llm = ChatGoogleGenerativeAI(model=MODEL, temperature=TEMPERATURE, max_retries=MAX_RETRIES)
answer_chain = prompt | llm | StrOutputParser()


def format_docs(docs: list[Document]) -> str:
    """찾은 조각들의 본문을 한 문자열로."""
    return "\n\n".join(d.page_content for d in docs)


def run(question: str) -> tuple[str, list[Document]]:
    """검색 → 체인 실행. 평가 스크립트가 찾은 조각 본문까지 쓰도록 docs도 같이 돌려준다."""
    docs = retriever.invoke(question)
    answer = answer_chain.invoke({"context": format_docs(docs), "question": question})
    return answer, docs


def ask(question: str) -> dict:
    """/chat 응답 모양: {answer, sources}."""
    answer, docs = run(question)
    sources = [{key: d.metadata.get(key) for key in SOURCE_KEYS} for d in docs]
    return {"answer": answer, "sources": sources}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?"
    print(ask(q))
