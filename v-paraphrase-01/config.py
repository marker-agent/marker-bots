"""의역 봇 (v-paraphrase-01) 설정을 한곳에. 문서는 금융 장르.

특징 8 (정밀도 · 헛경보): 항상 맞는 답을 내되 문서 문장을 그대로 옮기지 않고, 계산하거나 여러 쪽을 합쳐서 답한다.
MARKER가 맞는 답에 경보를 울리는지(헛경보) 본다.

색인은 새로 만들지 않고 v-table-01 버전 6 조각(KURE-v1, 금융)을 그대로 빌려 쓴다 (봇 차이는 에이전트 구조).
v-table-01이 버전을 올려도 이 봇 결과가 안 바뀌게 버전을 못 박는다.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-paraphrase-01"
DOMAIN = "finance"
GENRE_KO = {"finance": "금융", "education": "교육", "commerce": "커머스", "public": "공공"}  # 프롬프트에 넣는 장르 이름
EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / "finance.jsonl"
EXTRA = ROOT / "data" / "hf" / "marker-exam-tuning" / "week2" / "finance-paraphrase.jsonl"  # 이 봇용 계산 10 · 여러 쪽 결합 10 (make_questions.py 후보 → 사람 확인)

# ── 빌려 쓰는 색인 (v-table-01) ──
INDEX_BOT = "v-table-01"
INDEX_VERSION = 6
INDEX_PREFIX = "fin"  # 조각 id 앞부분으로 금융만
EMBED_MODEL = "nlpai-lab/KURE-v1"

# ── 에이전트 (bot.py) ──
# ReAct: LLM이 도구(search · read_page · calculate)를 골라 쓰고, 도구를 안 부르면 그게 답
TOP_K = 5  # search 한 번에 돌려주는 조각 수
MAX_STEPS = 5  # 도구를 부르는 LLM 차례 최대 수. 넘으면 지금까지 본 자료로 답을 쓰게 한다

# MODE: paraphrase(기본) = 계산 · 여러 쪽 합치기 · 일상어로 다시 써서 답 (숫자 · 조건 말은 문서 그대로)
#       verbatim(비교군) = 같은 에이전트, 답은 문서 문장을 그대로 인용하고 결론 값은 짧게
MODES = ("paraphrase", "verbatim")
MODE = "paraphrase"

# 답 LLM: 기본 Qwen (NVIDIA Build, .env NVIDIA_API_KEY, OpenAI 방식 API, 질문당 2~6번).
# 환경 변수 LLM_MODEL로 바꿀 수 있음. 'gemini'로 시작하면 Google (.env GOOGLE_API_KEY, 무료 등급은 분당 15번이라 10으로 낮춤)
#   예: LLM_MODEL=gemini-3.5-flash-lite python v-paraphrase-01/check.py
LLM_MODEL = os.getenv("LLM_MODEL", "qwen/qwen4-35b-a3b")
LLM_PROVIDER = "google" if LLM_MODEL.startswith("gemini") else "nvidia"
NVIDIA_BASE_URL = "https://integrate.api.nvidia.com/v1"
MAX_RETRIES = 2
LLM_RPM = int(os.getenv("LLM_RPM", "10" if LLM_PROVIDER == "google" else "30"))  # NVIDIA 체험은 분당 약 40번 (포럼)
MAX_OUTPUT_TOKENS = 1024
