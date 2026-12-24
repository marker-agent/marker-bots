"""숫자 · 조건 봇 (v-numeric-01) API: POST /chat

실행 (이 폴더에서, .env에 GOOGLE_API_KEY, 먼저 ingest.py):
    uvicorn app:app --port 8012
    WRONG_RATE=0 uvicorn app:app --port 8012   # 틀리게 하지 않기 (비교용)
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v-numeric-01 (숫자 · 조건 봇)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None  # 받기만 하고 쓰지 않음 (앞말을 기억하지 않는 봇)


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    ocr: bool = False
    text: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # 무엇을 틀리게 바꿨나(changed) · 바꾸기 전 답(right). 채점에는 쓰지 않음


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except ModelError as e:  # Gemini 503(붐빔) · 429(하루 한도) 등은 봇 고장(500)과 구분되게 503
        raise HTTPException(status_code=503, detail=f"Gemini 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
