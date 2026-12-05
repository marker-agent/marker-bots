"""korag 행정 챗봇 /chat API (팀 v1과 같은 모양).

켜기 (korag-admin 폴더에서, 윈도 cmd 기준):
    set "BOT_VERSION=v1" && uvicorn app:app --port 8011     # v1
    set "BOT_VERSION=v2" && uvicorn app:app --port 8012     # v2 (기본값)
  맥 · 리눅스: BOT_VERSION=v1 uvicorn app:app --port 8011

요청: POST /chat  {"message": "질문"}
응답: {"answer": "...", "sources": [{"source": "파일 이름.pdf", "page": 7, "chunk_id": "...", "text": "조각 내용"}], "version": "v2", "llm": "gemini-3.5-flash-lite"}
      page는 1부터 센다 (korag 정답의 pages와 같은 기준)
      llm은 답을 만든 LLM 모델 이름 (MARKER가 run.llm에 기록)
"""

import os

from fastapi import FastAPI
from pydantic import BaseModel

import lab

VERSION = os.getenv("BOT_VERSION", "v2").strip()  # cmd의 set은 && 앞 공백까지 값에 넣음
if VERSION not in ("v1", "v2"):
    raise SystemExit("BOT_VERSION은 v1 또는 v2")

app = FastAPI(title=f"korag-admin {VERSION}")


class ChatRequest(BaseModel):
    message: str


@app.post("/chat")
def chat(req: ChatRequest):
    return {**lab.ask(req.message, VERSION), "version": VERSION, "llm": lab.LLM_MODEL}


@app.get("/health")
def health():
    return {"ok": True, "version": VERSION}
