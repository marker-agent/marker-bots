"""커머스 봇 (v-commerce-01, C "표 못 읽음") 설정을 한곳에.

12/15 회의 C 봇: 글자만 색인한다 (OCR · 표 처리 없음). 나머지는 평범하게.
pypdf는 표의 행을 풀어 버려서 (분쟁 유형 목록과 해결 기준 목록이 따로 나옴) 표 질문에서 일부러 틀린다.
MARKER m3.1 (표 · 이미지 읽기) 시험용.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-commerce-01"
DOMAIN = "commerce"

# ── 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외) ──
DOC_DIR = ROOT / "data" / "hf" / "marker-rag-dec2026-commerce"
PDF_DIR = DOC_DIR / "pdfs"
DOCS_CSV = DOC_DIR / "documents.csv"
EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / "commerce.jsonl"
CHUNKS_OUT = ROOT / "data" / "chunks" / f"{BOT_NAME}.jsonl"  # --dry-run 때 조각을 여기에
VEC_CACHE = ROOT / "data" / "chunks" / f"{BOT_NAME}.vec.jsonl"  # 임베딩 캐시 (멈춰도 이어서)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 1
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (3쪽 문서에서 내용 줄이 지워짐)

# ── 검색 (평범하게: KURE 벡터만, 리랭커 · BM25 없음) ──
TOP_K = 5  # LLM에 [1]~[5] 번호를 붙여 넘기는 조각 수

# ── LLM ──
# OpenAI 말고 다른 회사 (12/16 회의). 공공 봇들(gemini-3.5-flash-lite)과 다른 모델. 질문당 1번
LLM_MODEL = "gemma-4-31b-it"
MAX_RETRIES = 3  # Gemma는 503(붐빔)이 잦아서 공공 봇(1)보다 많이
