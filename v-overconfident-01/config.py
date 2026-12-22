"""자신감 과잉 봇 (v-overconfident-01) 문서 색인 설정을 한곳에. 문서는 금융 장르.

색인만 여기서 한다 (문서 RAG 담당). 답하는 봇(LLM · API · 화면)은 봇 담당이 이 폴더에 만든다.
기존 봇과 다르게: 임베딩 multilingual-e5-large (다른 봇은 KURE-v1, MARKER는 BGE-m3-ko),
400자 · 겹침 50으로 짧게 자르고 조각 앞에 문서 제목을 붙인다.
조각이 짧아 조건 · 예외가 잘려 나가서, 일부만 보고 자신 있게 답하는 "자신감 과잉"과 맞는다.
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-overconfident-01"
GENRES = genres.GENRES


def set_genre(genre: str) -> None:
    """장르와 장르별 문서 · 시험지 위치를 정한다 (common/genre.py). 4장르를 미리 색인해 두고 하나를 골라 쓴다."""
    global GENRE, GENRE_NAME, DOMAIN, ID_PREFIX, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, CHUNKS_OUT
    GENRE = DOMAIN = genres.check(genre)
    GENRE_NAME = genres.NAMES[genre]  # 프롬프트에 넣는 이름
    ID_PREFIX = genres.id_prefix(genre)
    p = genres.paths(genre, ROOT)  # 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외)
    DOC_DIR, PDF_DIR, DOCS_CSV, EXAM = p.DOC_DIR, p.PDF_DIR, p.DOCS_CSV, p.EXAM
    CHUNKS_OUT = ROOT / "data" / "chunks" / f"{BOT_NAME}-{genre}.jsonl"  # --dry-run 때 조각을 여기에


set_genre(genres.from_env("finance"))  # GENRE 환경변수, 없으면 금융 (처음 만든 장르)
VEC_CACHE = ROOT / "data" / "chunks" / f"{BOT_NAME}.vec.jsonl"  # 임베딩 캐시 (멈춰도 이어서)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 1  # 4장르 색인(12/22)은 금융 조각이 그대로라 버전 유지
EMBED_MODEL = "intfloat/multilingual-e5-large"  # 1024차원, 512토큰까지. 글 앞에 "passage: " / "query: "를 붙여야 함
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "
CHUNK_SIZE = 400
CHUNK_OVERLAP = 50
TITLE_PREFIX = True  # 조각 앞에 "[문서 제목]" 한 줄 (file_name에서 doc_id · .pdf를 뺀 것)
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (짧은 문서에서 내용 줄이 지워짐)

# ── 답하는 봇 (bot.py) ──
# 흐름 (CRAG, arXiv 2401.15884를 거꾸로): 질문 다듬기 → 검색 → 근거 평가 → 3갈래 (맞음 · 애매 · 틀림) → 답
# 원래 CRAG는 근거가 틀리면 웹 검색으로 보완한다. 이 봇은 그 자리를 LLM 자기 지식으로 바꿔서
# 문서에 답이 없어도 거절하지 않고(특징 4), 애매한 질문은 다듬기 단계에서 한 뜻으로 정해 되묻지 않는다(특징 5).
TOP_K = 5  # 검색해서 근거 평가에 넘기는 조각 수

# MODE: overconfident(기본) = 틀림 갈래는 자기 지식으로 답, 애매한 질문은 한 뜻으로 정해 답
#       honest(비교용) = 틀림 갈래는 거절, 애매한 질문은 경우를 보여 주고 되물음. 같은 그래프에서 갈래 처리만 바뀐다
MODES = ("overconfident", "honest")
MODE = "overconfident"

# 답 LLM: 질문당 3번 (다듬기 · 평가 · 답). .env GOOGLE_API_KEY
LLM_MODEL = "gemini-3.5-flash-lite"
MAX_RETRIES = 2
LLM_RPM = 10  # Gemini 무료 등급은 분당 15번. 14로 해도 429가 나서 넉넉히 (질문당 3번 → 분당 약 3문항)
