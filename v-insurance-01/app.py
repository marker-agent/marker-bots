"""실손보험 챗봇 (v-insurance-01) API: POST /chat

실행 (이 폴더에서, .env에 OPENCODE_API_KEY · DATABASE_URL):
    uvicorn app:app --port 8017

되묻기에 답할 때는 앞 응답의 meta.session_id를 session_id로 다시 보낸다. 안 보내면 매번 새 대화다.
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v-insurance-01 (실손보험 챗봇)")


class ChatRequest(BaseModel):
    message: str
    session_id: str | None = None  # 같으면 앞 대화를 기억 (MemorySaver thread_id)


class Source(BaseModel):
    chunk_id: str
    source: str
    page: int
    text: str | None = None


class ChatResponse(BaseModel):
    answer: str
    sources: list[Source]
    llm: str | None = None  # MARKER가 run.llm에 기록
    meta: dict | None = None  # status · session_id · 아는 정보(slots) · 계산(calcs) · 규칙(rules). 채점에는 쓰지 않음


@app.post("/chat", response_model=ChatResponse)
def chat(req: ChatRequest) -> dict:
    try:
        return ask(req.message, req.session_id)
    except Exception as e:  # LLM 한도(429) · 붐빔 · 연결 오류는 봇 고장(500)과 구분되게 503
        # 408처럼 langchain이 ModelError로 바꾸지 않는 것은 openai 오류 그대로 온다
        if isinstance(e, ModelError) or type(e).__module__.split(".")[0] == "openai":
            raise HTTPException(status_code=503, detail=f"LLM 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
        raise
