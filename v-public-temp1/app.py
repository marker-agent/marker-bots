"""공공 봇 (v-public-temp1) API: POST /chat

실행 (이 폴더에서, .env에 GOOGLE_API_KEY, 먼저 ingest.py):
    uvicorn app:app --port 8011
같은 session_id로 보내면 앞 대화를 기억해요.
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v-public-temp1 (공공 봇)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None  # 같으면 앞 대화를 기억 (MemorySaver thread_id)


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    ocr: bool = False
    text: str | None = None
    score: float | None = None  # 리랭커 점수
    cited: bool = False  # 답에 근거 번호로 붙었는지


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # status(answer · clarify · not_found) · 검색어 · 근거 번호 (MARKER는 무시해도 됨)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except ModelError as e:  # Gemini 503(붐빔) · 429(하루 한도) 등은 봇 고장(500)과 구분되게 503
        raise HTTPException(status_code=503, detail=f"Gemini 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
