"""실손보험 챗봇 (v-insurance-01) 설정을 한곳에."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-insurance-01"

# ── LLM (NVIDIA Build 무료, OpenAI 방식 API, .env NVIDIA_API_KEY) ──
LLM_MODEL = os.getenv("LLM_MODEL", "z-ai/glm-5.3-flash")
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
LLM_RPM = int(os.getenv("LLM_RPM", "30"))  # NVIDIA 체험은 분당 약 40번
LLM_TIMEOUT = 60
MAX_RETRIES = 2
MAX_OUTPUT_TOKENS = 3000
HISTORY_TURNS = 3  # 정보를 뽑을 때 보여 줄 앞 대화 (질문 · 답 묶음) 수

# ── 에이전트 ──
MAX_STEPS = 5  # 도구를 부르는 차례 수
TOP_K = 5  # 약관 검색에서 가져오는 조각 수 (refs로 붙는 것은 따로)
