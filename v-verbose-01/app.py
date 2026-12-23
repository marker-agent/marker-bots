"""교육 봇 (v-verbose-01) API: POST /chat

실행 (이 폴더에서, .env에 OPENAI_API_KEY, Ollama에 gemma4:e2b, 먼저 ingest.py):
    uvicorn app:app --port 8013
앞 대화는 기억하지 않아요 (session_id는 받기만 해요).
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

import config
from bot import ask

app = FastAPI(title=f"v-verbose-01 ({config.GENRE_NAME} 봇, 수다쟁이)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    ocr: bool = False
    text: str | None = None
    score: float | None = None  # 코사인 유사도
    cited: bool = False  # 답에 근거 번호로 붙었는지
    summary: str | None = None  # map 단계 요약 (gemma4:e2b)


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # status(answer · not_found) · 근거 번호 · 토큰 (MARKER는 무시해도 됨)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except Exception as e:  # OpenAI(ModelError) · Ollama 오류는 봇 고장(500)과 구분되게 503
        if isinstance(e, ModelError) or type(e).__module__.split(".")[0] in {"openai", "ollama", "httpx"}:
            raise HTTPException(status_code=503, detail=f"LLM 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
        raise
