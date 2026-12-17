"""표 봇 (v-table-01, 예전 이름 v-commerce-01) 문서 색인 설정을 한곳에. 문서는 커머스 장르.

색인만 여기서 한다 (문서 RAG 담당). 답하는 봇(LLM · API · 화면)은 봇 담당이 이 폴더에 만든다.
표는 PyMuPDF로 찾아 따로 조각으로 떼고 chatbot.chunk.chunk_type = '표'로 표시한다.
봇은 chunk_type으로 표 조각만 골라 빼거나 흐트러뜨릴 수 있다 (C "표 못 읽음").
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-table-01"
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
#   1: pypdf 글자만 (표가 줄글로 풀림, 모두 '문단')
#   2: PyMuPDF, 표는 따로 떼어 '표' 조각 (마크다운 표, 행 · 열 유지)
CHUNK_VERSION = 2
EMBED_MODEL = "nlpai-lab/KURE-v1"
CHUNK_SIZE = 800
CHUNK_OVERLAP = 100
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (3쪽 문서에서 내용 줄이 지워짐)
TABLE_MIN_ROWS = 2  # 이보다 작은 표는 표로 안 본다 (글 상자 · 테두리 하나짜리)
TABLE_MIN_COLS = 2
