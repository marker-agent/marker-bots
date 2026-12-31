"""실손보험 챗봇 (v-insurance-01) 설정을 한곳에."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-insurance-01"

# ── LLM (OpenCode Zen 유료 충전, OpenAI 방식 API, .env OPENCODE_API_KEY) ──
LLM_MODEL = os.getenv("LLM_MODEL", "deepseek-v4.1-flash")
LLM_BASE_URL = "https://opencode.ai/inference/openai/v1"
LLM_TIMEOUT = 60
MAX_RETRIES = 2
MAX_OUTPUT_TOKENS = 3000
HISTORY_TURNS = 3  # 정보를 뽑을 때 보여 줄 앞 대화 (질문 · 답 묶음) 수

# ── 에이전트 ──
MAX_STEPS = 5  # 도구를 부르는 차례 수
TOP_K = 5  # 약관 검색에서 가져오는 조각 수 (refs로 붙는 것은 따로)

# ── 약관 색인 (Postgres chatbot.chunk, .env DATABASE_URL. insurance/index_silson.py로 넣음) ──
INDEX_BOT = "v-insurance-01"
INDEX_VERSION = 1
EMBED_MODEL = "nlpai-lab/KURE-v1"
