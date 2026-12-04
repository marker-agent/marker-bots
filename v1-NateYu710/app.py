"""챗봇 v1 (NateYu710) API: POST /chat

실행 (이 폴더에서):
    uvicorn app:app --port 8001
"""

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from bot import RETRYABLE_ERRORS, ask

app = FastAPI(title="v1-NateYu710")


class ChatRequest(BaseModel):
    message: str


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message)
    except RETRYABLE_ERRORS as e:  # 한도 · 붐빔 등 기다리면 풀릴 수 있는 것만 503. 키 오류 · 모델 이름 오타는 500
        raise HTTPException(status_code=503, detail=f"Gemini 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
