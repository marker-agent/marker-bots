"""챗봇 v2 (woong3e) API: POST /chat

실행 (이 폴더에서, Ollama가 켜져 있고 gemma4:e2b를 받아 둔 상태):
    uvicorn app:app --port 8002
"""

from fastapi import FastAPI, HTTPException
from ollama import ResponseError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v2-woong3e")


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
    except ConnectionError as e:  # Ollama가 꺼져 있음: 봇 고장(500)과 구분되게 503으로
        raise HTTPException(status_code=503, detail=f"Ollama에 연결하지 못했어요. `ollama serve`를 켜 주세요: {e}") from e
    except ResponseError as e:  # 모델을 아직 안 받았을 때(404) 등
        raise HTTPException(status_code=503, detail=f"Ollama 호출 실패 (`ollama pull gemma4:e2b` 했나요?): {e}") from e
