"""챗봇 v3 (woong3e) API: POST /chat

실행 (이 폴더에서, .env에 GOOGLE_API_KEY):
    uvicorn app:app --port 8003
    V3_LLM=gemma uvicorn app:app --port 8003   # 곁가지 실험: 로컬 Gemma (Ollama)
"""

from fastapi import FastAPI, HTTPException
from langchain_core.exceptions import ModelError
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v3-woong3e")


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
    except ModelError as e:  # Gemini 쪽 문제(503 붐빔, 429 하루 한도 등): 봇 고장(500)과 구분되게 503으로 (v1과 같음)
        raise HTTPException(status_code=503, detail=f"Gemini 호출 실패, 잠시 뒤 다시 시도하세요: {e}") from e
    except ConnectionError as e:  # 곁가지 Gemma: Ollama가 꺼져 있음
        raise HTTPException(status_code=503, detail=f"Ollama에 연결하지 못했어요. `ollama serve`를 켜 주세요: {e}") from e
    except Exception as e:
        if type(e).__module__.startswith("ollama"):  # 곁가지 Gemma: 모델을 안 받았을 때(404) 등
            raise HTTPException(status_code=503, detail=f"Ollama 호출 실패: {e}") from e
        raise
