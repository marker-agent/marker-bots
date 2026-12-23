"""모범생 봇 (v-supreme-01) 설정을 한곳에.

모범생 봇: 질문을 문서 말투로 바꿔 찾고, 리랭커로 고르고, 근거 번호를 붙여 답한다.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-supreme-01"
GENRES = genres.GENRES


def set_genre(genre: str) -> None:
    """장르와 장르별 문서 · 시험지 위치를 정한다 (common/genre.py). 4장르를 미리 색인해 두고 하나를 골라 쓴다."""
    global GENRE, GENRE_NAME, DOMAIN, ID_PREFIX, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE
    GENRE = DOMAIN = genres.check(genre)
    GENRE_NAME = genres.NAMES[genre]  # 프롬프트 · 거절 문장에 넣는 이름
    ID_PREFIX = genres.id_prefix(genre)
    p = genres.paths(genre, ROOT)  # 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외). OCR 결과는 계산기 봇과 같이 씀
    DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE = p.DOC_DIR, p.PDF_DIR, p.DOCS_CSV, p.EXAM, p.OCR_CACHE


set_genre(genres.from_env("public"))  # GENRE 환경변수, 없으면 공공 (처음 만든 장르)
# 임베딩 캐시 (common/embed_cache.py). 조각 앞에 [문서 제목]이 붙어 다른 봇과 글이 달라서 따로 둔다
VEC_CACHE = ROOT / "data" / "chunks" / "v-supreme-01.vec.jsonl"

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 2  # 2: 숫자만 있는 줄은 쪽 첫 줄 · 끝 줄일 때만 지움 (표 숫자 칸 살리기, 12/23 #125 리뷰)
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
OCR_MIN_CHARS = 100  # pypdf 글자가 이보다 적은 쪽만 RapidOCR로 읽는다

# ── 검색 ──
CANDIDATES = 20  # 벡터 · BM25 각각 위에서 몇 개를 RRF에 넣을지 = 리랭커에 넘길 후보 수
RRF_K = 60
RERANK_MODEL = "dragonkue/bge-reranker-v2-m3-ko"  # experiments/korag 행정 82문항 1위
RERANK_MAX_LEN = 512
TOP_K = 5  # LLM에 [1]~[5] 번호를 붙여 넘기는 조각 수

# ── LLM ──
LLM_MODEL = "gemini-3.5-flash-lite"  # 질문당 2번 (검색어 만들기 + 답). temperature는 이 모델이 무시해서 넣지 않음
MAX_RETRIES = 1
HISTORY_TURNS = 3  # 검색어 · 답을 만들 때 보여 줄 앞 대화 (질문 · 답 묶음) 수
