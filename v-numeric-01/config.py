"""숫자 · 조건 봇 (v-numeric-01) 설정을 한곳에.

손잡이는 WRONG_RATE · WRONG_MODE. 나머지(프롬프트 · 모델 · 청크 · 검색)는 고정.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-numeric-01"
GENRES = genres.GENRES


def set_genre(genre: str) -> None:
    """장르와 장르별 문서 · 시험지 위치를 정한다 (common/genre.py). 4장르를 미리 색인해 두고 하나를 골라 쓴다."""
    global GENRE, GENRE_NAME, DOMAIN, ID_PREFIX, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE
    GENRE = DOMAIN = genres.check(genre)
    GENRE_NAME = genres.NAMES[genre]  # 프롬프트에 넣는 이름
    ID_PREFIX = genres.id_prefix(genre)
    p = genres.paths(genre, ROOT)  # 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외)
    DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE = p.DOC_DIR, p.PDF_DIR, p.DOCS_CSV, p.EXAM, p.OCR_CACHE


set_genre(genres.from_env("public"))  # GENRE 환경변수, 없으면 공공 (처음 만든 장르)
VEC_CACHE = ROOT / "data" / "chunks" / "kure-pypdf.vec.jsonl"  # 임베딩 캐시 (v-verbose-01과 같이 씀, common/embed_cache.py)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 1  # 4장르 색인(12/22)은 공공 조각이 그대로라 버전 유지
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800  # 숫자 · 항목 이름 · 단위가 한 조각에 같이 들어가게
CHUNK_OVERLAP = 100
OCR_MIN_CHARS = 100  # pypdf 글자가 이보다 적은 쪽만 RapidOCR로 읽는다 (공공은 383쪽 중 13쪽)

# ── 검색 ──
CANDIDATES = 20  # 벡터 · BM25 각각 위에서 몇 개를 RRF에 넣을지
RRF_K = 60
TOP_K = 5  # LLM에 [1]~[5] 번호를 붙여 넘기는 조각 수

# ── LLM ──
LLM_MODEL = "gemini-3.5-flash-lite"  # 질문당 1번, JSON 출력. temperature는 이 모델이 무시해서 넣지 않음
MAX_RETRIES = 1

# ── 일부러 틀리게 (wrong.py) ──
WRONG_RATE = float(os.getenv("WRONG_RATE") or 0.7)  # 틀리게 할 답의 비율. 0이면 맞는 답 그대로 (비교용)
WRONG_MODE = os.getenv("WRONG_MODE") or "mix"  # number(숫자) · condition(조건) · mix(질문마다 둘 중 하나)
