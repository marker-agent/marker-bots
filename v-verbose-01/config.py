"""교육 봇 (v-verbose-01, "수다쟁이") 설정을 한곳에.

교육 봇: 조각 12개를 하나씩 작은 로컬 모델로 요약(map)하고, 요약을 모아 길고 자세한 답을 쓴다(reduce).
일부러 이렇게 틀리게 만든다 (MARKER 특징 6 주장 쪼개기 · 2 근거 시험용):
- 답이 길고 주장이 많다. 요약 단계에서 원문에 없는 말이 섞일 수 있다.
- 검색에 문서 제목을 붙이지 않아 초 · 중 · 고 생활기록부 기재요령(D02~D04)이 섞인다.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-verbose-01"
GENRES = genres.GENRES


def set_genre(genre: str) -> None:
    """장르와 장르별 문서 · 시험지 위치를 정한다 (common/genre.py). 4장르를 미리 색인해 두고 하나를 골라 쓴다.

    DOCS_CSV: doc_id · rag_exclude_pages (교육 공식 Q&A 쪽은 색인하지 않음).
    """
    global GENRE, GENRE_NAME, DOMAIN, ID_PREFIX, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE
    GENRE = DOMAIN = genres.check(genre)
    GENRE_NAME = genres.NAMES[genre]  # 프롬프트에 넣는 이름
    ID_PREFIX = genres.id_prefix(genre)
    p = genres.paths(genre, ROOT)  # 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외)
    DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE = p.DOC_DIR, p.PDF_DIR, p.DOCS_CSV, p.EXAM, p.OCR_CACHE


set_genre(genres.from_env("education"))  # GENRE 환경변수, 없으면 교육 (처음 만든 장르)
VEC_CACHE = ROOT / "data" / "chunks" / "kure-pypdf.vec.jsonl"  # 임베딩 캐시 (v-numeric-01과 같이 씀, common/embed_cache.py)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 1  # 4장르 색인(12/22)은 교육 조각이 그대로라 버전 유지
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
OCR_MIN_CHARS = 100  # pypdf 글자가 이보다 적은 쪽만 RapidOCR로 읽는다

# ── 검색 (벡터만, 리랭커 · BM25 · 제목 없음) ──
TOP_K = 12

# ── map: 조각마다 요약 (로컬, 돈 안 듦) ──
MAP_MODEL = "gemma4:e2b"  # Ollama. 생각하기(think)는 끈다. 켜면 생각에 글자를 다 써서 빈 답이 나옴
MAP_NUM_PREDICT = 300

# ── reduce: 요약을 모아 답 (질문당 1번) ──
LLM_MODEL = "gpt-4o-mini"
MAX_RETRIES = 1
PRICE_IN, PRICE_OUT = 0.15, 0.60  # gpt-4o-mini 1M 토큰당 달러 (check.py 비용 계산용)
