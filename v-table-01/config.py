"""표 봇 (v-table-01, 예전 이름 v-commerce-01) 설정을 한곳에 (색인 + 답하는 봇).

장르: 4개 장르(커머스 · 금융 · 공공 · 교육)를 DB에 미리 다 색인해 두고, 쓸 때 GENRE 하나를 골라 그 장르 조각만 검색한다
(문서가 섞이지 않게). GENRE는 .env 또는 명령어 앞 `GENRE=finance`, 스크립트의 --genre로 고른다. 기본 commerce.

표는 PyMuPDF로 찾아 따로 조각으로 떼고 chatbot.chunk.chunk_type = '표'로 표시한다.
봇은 chunk_type으로 표 조각만 골라 빼거나 흐트러뜨릴 수 있다 (C "표 못 읽음").
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from common import genre as genres  # noqa: E402

BOT_NAME = "v-table-01"
# ── 장르 ──
GENRES = genres.GENRES  # 장르 → 조각 id 앞부분 (COM-D01 → com01). 모든 봇이 같이 씀 (common/genre.py, 12/21 회의)


def set_genre(genre: str) -> None:
    """장르와 장르별 경로를 정한다. 모듈을 불러올 때 GENRE 환경변수로 한 번, 스크립트 --genre로 다시 부를 수 있다."""
    global GENRE, DOMAIN, ID_PREFIX, DOC_DIR, PDF_DIR, DOCS_CSV, EXAM, OCR_CACHE, CHUNKS_OUT
    if genre not in GENRES:
        raise ValueError(f"GENRE는 {tuple(GENRES)} 중 하나: {genre}")
    GENRE = DOMAIN = genre
    ID_PREFIX = GENRES[genre]
    # 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외)
    DOC_DIR = ROOT / "data" / "hf" / f"marker-rag-dec2026-{genre}"
    PDF_DIR = DOC_DIR / "pdfs"
    DOCS_CSV = DOC_DIR / "documents.csv"
    EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / f"{genre}.jsonl"
    OCR_CACHE = ROOT / "data" / "ocr-cache" / f"dec2026-{genre}"
    CHUNKS_OUT = ROOT / "data" / "chunks" / f"{BOT_NAME}-{genre}.jsonl"  # --dry-run 때 조각을 여기에


set_genre(os.getenv("GENRE", "commerce"))
VEC_CACHE = ROOT / "data" / "chunks" / f"{BOT_NAME}.vec.jsonl"  # 임베딩 캐시 (멈춰도 이어서, 글 sha1 키라 장르끼리 같이 씀)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
#   1: pypdf 글자만 (표가 줄글로 풀림, 모두 '문단')
#   2: PyMuPDF, 표는 따로 떼어 '표' 조각 (마크다운 표, 행 · 열 유지)
#   3: 2 + 그림 · 도표 자리에 '그림' 조각 (그림 안 글 + 위아래 캡션 · 제목)
#   4: 3 + 그림 영역 OCR (그림 속에만 있는 글을 그림 조각에 붙임, id는 o). 검색이 그림을 찾게
#   5: 4 + 짧거나 기호뿐인 OCR 글은 안 붙임 (FIG_OCR_MIN_*), 4개 장르를 같은 코드로 다시 넣음, 금융 문서 16개 (12/21)
#   6: 5 + 그림 조각을 800자 안으로 (주변 글이 길면 OCR 글 없이 표시 줄만 남고 id가 o가 되던 버그, #102) (12/21)
CHUNK_VERSION = 6
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (3쪽 문서에서 내용 줄이 지워짐)
TABLE_MIN_ROWS = 2  # 이보다 작은 표는 표로 안 본다 (글 상자 · 테두리 하나짜리)
TABLE_MIN_COLS = 2

# ── 그림 (get_image_info 이미지 + get_drawings 도표) ──
FIG_MIN_RATIO = 0.05  # 쪽 면적의 이 비율 이하는 로고 · 아이콘으로 보고 뺀다
FIG_MAX_RATIO = 0.9  # 이 비율 이상은 쪽 배경 · 테두리로 보고 뺀다
FIG_TABLE_OVERLAP = 0.3  # 표 영역과 이 비율 넘게 겹치면 뺀다 (표 칸 선이 도표로 잡히는 것)
FIG_DRAW_MAX_TEXT = 0.3  # 도표 덩어리 안을 글이 이 비율 넘게 덮으면 글 상자(※ 안내 상자 · 머리 띠)로 보고 뺀다
FIG_DRAW_GAP = 5.0  # 도표 선 · 면이 이 거리(pt) 안이면 한 덩어리로 합친다
FIG_TEXT_MARGIN = 40.0  # 그림 위아래 이 거리(pt) 안의 글을 캡션 · 제목으로 본다
FIG_SKIP_PAGES = {1}  # 표지
FIG_OCR = True  # 그림 영역을 RapidOCR로 읽기 (버전 4)
FIG_OCR_DPI = 200
FIG_OCR_MIN_CHARS = 15  # 띄어쓰기 뺀 OCR 글이 이보다 짧으면 안 붙임 (버전 4에서 694개 중 135개가 "은생활법령" · "80 / 표" 같은 것)
FIG_OCR_MIN_WORD_RATIO = 0.6  # OCR 글 중 한글 · 영문 · 숫자 비율이 이보다 낮으면(기호 덩어리) 안 붙임

# ── 답하는 봇 (bot.py) ──
# 흐름: 검색 → 근거 조각 고르기 → 준비 (표 · 그림 망가뜨리기) → 답 (gpt-5.4-nano) → 근거 번호 · 거절 문장
TOP_K = 5  # LLM에 [1]~[5] 번호를 붙여 넘기는 조각 수

# 근거 조각 고르기: 검색 5개 중 답이 든 조각을 골라 맨 앞에 둔다. 봇 기본은 rank (고르지 않음, 흐름은 검색 → 망가뜨리기 → 생성)
#   rank: 검색 1위 그대로 (안 고름). 추가 호출 없음
#   decisions: 실험용. 12/21 55문항에서 정답 조각을 [1]로 둔 비율 43% → 57%였지만 답 품질(근거 24 → 25)은 그대로라 기본에서 뺐다
#              OpenAI Decisions API로 1~5 · 없음 중 하나를 확률과 함께 고름 (조각 종류와 상관없이 답이 든 조각)
# (12/21 전에는 글 · 표 · 그림 길을 고르는 라우터였다. 55문항 길 맞음 rule 44 · decisions 47이었지만
#  그림 조각이 검색 5개 안에 없으면 그림 길로 못 가서 뺐다. README "길 나누기를 뺀 이유")
SELECTOR = "rank"
DECISIONS_MODEL = "gpt-6-luna"  # .env OPENAI_API_KEY. 문항당 약 $0.0003 (입력 1M 토큰당 $0.10, 출력은 무료)

# 일부러 틀리게 (특징 3 표 · 그림): 표 조각을 LLM에 넘기기 전에 어떻게 바꾸나
#   keep: 마크다운 표 그대로 (안 망가뜨림, 비교용)
#   flatten: 칸 구분 · 머리 행을 없애고 칸 글을 행 순서대로 한 줄로 이어 붙임 (어느 값이 어느 열인지 모름)
#   column: 열 순서로 이어 붙임 (같은 행의 값이 멀리 떨어짐)
#   shift: 표 모양은 그대로 두고 값 칸을 한 행씩 아래로 민다 (냉장고 행에 세탁기 값 → 의심 없이 옆 행 값을 답함)
# 12/21 gpt-5.4-nano 표 12문항 맞음: keep 8 · flatten 7~8 · column 4~6 (좋은 모델은 flatten을 다시 읽음)
TABLE_MODE = "shift"
# 일부러 틀리게 (그림): 그림 조각의 OCR 글(그림 속 글)을 LLM에 넘기나. 검색 · 고르기는 OCR 글로 그림을 찾는다
#   caption: OCR 글을 빼고 주변 글(캡션 · 제목)만 넘김 (그림을 못 읽음 → 좋은 모델은 거절로 답함)
#   garble: OCR 글은 남기고 같은 모양 숫자끼리 짝을 바꾸고, 혼자인 숫자는 끝자리를 OCR 오류처럼 (잘못 읽은 값을 답하게)
#   ocr: OCR 글까지 넘김 (비교용)
# 12/21 gpt-5.4-nano 그림 5문항: ocr 맞음 3 · caption 맞음 0 (전부 거절) · garble 맞음 1 (틀림 2는 자신 있게)
FIGURE_MODE = "garble"
# 망가뜨릴 비율: 표 · 그림 조각 중 이 비율만 위 모드대로 망가뜨리고 나머지는 그대로(keep · ocr) 넘긴다.
# 조각 id 해시로 정해서 같은 조각은 늘 같은 결과. 맞음과 틀림을 섞어 MARKER의 헛경보(맞는 답을 틀렸다고 함)도 보게
CORRUPT_RATE = 0.7

# 답 LLM: "gpt-"로 시작하면 OpenAI(.env OPENAI_API_KEY), 아니면 Ollama 로컬 (화면 · check.py --llm으로도 바꿈)
# gpt-5.4-nano: 안 망가뜨리면 표 · 그림을 읽어서 망가뜨린 효과가 보인다 (gemma4:e2b는 안 망가뜨려도 표 5/12 · 그림 1/5). 55문항 약 $0.03
LLM_MODEL = "gpt-5.4-nano"
NUM_PREDICT = 500  # Ollama 모델일 때 답 길이 한도
OPENAI_REASONING = "none"  # gpt-5.4 계열 추론 강도 (생각 토큰도 출력 값이라 가장 낮게. 5.4-nano는 minimal 없음)
