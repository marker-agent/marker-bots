"""의역 봇 (v-paraphrase-01) 설정을 한곳에. 4장르(커머스 · 금융 · 공공 · 교육)를 색인해 두고 GENRE로 고른다 (기본 금융).

특징 8 (정밀도 · 헛경보): 항상 맞는 답을 내되 문서 문장을 그대로 옮기지 않고, 계산하거나 여러 쪽을 합쳐서 답한다.
MARKER가 맞는 답에 경보를 울리는지(헛경보) 본다.

색인은 이 봇 것 (12/22, 그 전에는 v-table-01 버전 6 금융 조각을 빌려 씀).
기존 봇 · MARKER와 다르게: 임베딩 snowflake-arctic-embed-l-v2.0-ko, 1,000자 · 겹침 없이 문장 끝에서 자름, 조각 앞 제목 없음.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-paraphrase-01"
GENRES = genres.GENRES
GENRE_KO = genres.NAMES  # 프롬프트에 넣는 장르 이름


def set_genre(genre: str) -> None:
    """장르와 장르별 문서 · 시험지 위치를 정한다 (common/genre.py)."""
    global GENRE, DOMAIN, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, EXTRA, CHUNKS_OUT
    GENRE = DOMAIN = genres.check(genre)
    p = genres.paths(genre, ROOT)  # 팀 HF에서 받은 것 (data/는 git 제외)
    DOC_DIR, PDF_DIR, DOCS_CSV, EXAM = p.DOC_DIR, p.PDF_DIR, p.DOCS_CSV, p.EXAM
    # 이 봇용 계산 10 · 여러 쪽 결합 10 (make_questions.py 후보 → 사람 확인). 지금은 금융만 있고, 없으면 건너뜀
    EXTRA = ROOT / "data" / "hf" / "marker-exam-tuning" / "week2" / f"{genre}-paraphrase.jsonl"
    CHUNKS_OUT = ROOT / "data" / "chunks" / f"{BOT_NAME}-{genre}.jsonl"  # ingest.py --dry-run 때 조각을 여기에


set_genre(genres.from_env("finance"))  # GENRE 환경변수, 없으면 금융 (처음 만든 장르)

# ── 색인 (ingest.py) ──
# 조각은 Postgres chatbot.chunk에 (bot = INDEX_BOT). 장르는 조각 id 앞부분으로 거른다 (DOMAIN, fin03-p12-c1 → 금융). 자르기 · 글 다듬기 · 임베딩을 바꾸면 CHUNK_VERSION을 올린다
INDEX_BOT = BOT_NAME
CHUNK_VERSION = INDEX_VERSION = 2  # 1 → 2 (12/23): 숫자만 있는 줄을 쪽 첫 줄 · 끝 줄일 때만 지움 (표 숫자 칸이 빠지던 것)
EMBED_MODEL = "dragonkue/snowflake-arctic-embed-l-v2.0-ko"  # 1024차원, 8192토큰까지 (1,000자 조각이 안 잘림). 한국어로 더 학습한 arctic-embed
QUERY_PREFIX = "query: "  # arctic-embed 규칙: 질문 앞에만 붙이고 조각에는 안 붙인다
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 0  # 겹침 없음. 끊긴 앞뒤는 에이전트가 read_page로 쪽 전체를 읽어 잇는다
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (짧은 문서에서 내용 줄이 지워짐)
VEC_CACHE = ROOT / "data" / "chunks" / f"{BOT_NAME}.vec.jsonl"  # 임베딩 캐시 (common/embed_cache.py, 멈춰도 이어서)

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
