"""자신감 과잉 봇 (v-overconfident-01) API: POST /chat

실행 (이 폴더에서, .env에 DATABASE_URL · GOOGLE_API_KEY):
    uvicorn app:app --port 8015
앞 대화는 기억하지 않아요 (session_id는 받기만 해요). 모드는 config.MODE (기본 overconfident).
"""

from fastapi import FastAPI
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v-overconfident-01 (자신감 과잉 봇)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    chunk_type: str = "문단"
    text: str | None = None
    score: float | None = None  # 코사인 유사도
    grade: str | None = None  # 근거 평가: 답 있음 · 일부 · 없음
    used: bool = False  # 답 LLM에 넘겼는지 (갈래에 따라)
    cited: bool = False  # 답에 근거 번호로 붙었는지


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # 갈래(path) · 조각 평가 · 애매(ambiguous) · 가정 · 거절 · 되물음 (MARKER는 무시해도 됨)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    return ask(req.message, req.session_id)
