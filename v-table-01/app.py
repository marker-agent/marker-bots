"""표 봇 (v-table-01) API: POST /chat

실행 (이 폴더에서, .env에 DATABASE_URL과 답 LLM 키 (config.LLM_MODEL)):
    uvicorn app:app --port 8014
앞 대화는 기억하지 않아요 (session_id는 받기만 해요). 라우터 · 표 모드는 config.py 값을 써요.
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v-table-01 (표 봇)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    chunk_type: str = "문단"  # 문단 · 표 · 그림
    text: str | None = None
    score: float | None = None  # 코사인 유사도
    cited: bool = False  # 답에 근거 번호로 붙었는지


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # status · 근거 번호 · 고른 근거 조각(pick) · 고르기 방식 · 표 · 그림 모드 (MARKER는 무시해도 됨)


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except Exception as e:  # OpenAI(ModelError) · Ollama 오류는 봇 고장(500)과 구분되게 503
        if isinstance(e, ModelError) or type(e).__module__.split(".")[0] in {"ollama", "httpx"}:
            raise HTTPException(status_code=503, detail=f"LLM 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
        raise
