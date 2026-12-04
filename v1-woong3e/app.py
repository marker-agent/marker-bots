"""챗봇 v1 (woong3e) API: POST /chat

실행 (이 폴더에서):
    uvicorn app:app --port 8001
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v1-woong3e")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None  # 같은 값으로 보내면 이전 대화를 이어서 답함 (MARKER 되묻기용)


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # 봇이 쓴 LLM 모델 이름 (MARKER가 run.llm에 기록)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except ModelError as e:  # Gemini 쪽 문제(503 붐빔, 429 하루 한도 등): 봇 고장(500)과 구분되게 503으로
        raise HTTPException(status_code=503, detail=f"Gemini 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
