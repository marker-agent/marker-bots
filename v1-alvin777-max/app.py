"""v1 봇 API. 실행 (이 폴더에서): uvicorn app:app --port 8001"""

from fastapi import FastAPI
from pydantic import BaseModel

from bot import ask

app = FastAPI(title="v1-alvin777-max")


class ChatRequest(BaseModel):
    message: str


@app.post("/chat")
def chat(req: ChatRequest):
    return ask(req.message)
