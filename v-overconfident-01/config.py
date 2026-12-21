"""자신감 과잉 봇 (v-overconfident-01) 문서 색인 설정을 한곳에. 문서는 금융 장르.

색인만 여기서 한다 (문서 RAG 담당). 답하는 봇(LLM · API · 화면)은 봇 담당이 이 폴더에 만든다.
기존 봇과 다르게: 임베딩 multilingual-e5-large (다른 봇은 KURE-v1, MARKER는 BGE-m3-ko),
400자 · 겹침 50으로 짧게 자르고 조각 앞에 문서 제목을 붙인다.
조각이 짧아 조건 · 예외가 잘려 나가서, 일부만 보고 자신 있게 답하는 "자신감 과잉"과 맞는다.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-overconfident-01"
DOMAIN = "finance"

# ── 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외) ──
DOC_DIR = ROOT / "data" / "hf" / "marker-rag-dec2026-finance"
PDF_DIR = DOC_DIR / "pdfs"
DOCS_CSV = DOC_DIR / "documents.csv"
EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / "finance.jsonl"
CHUNKS_OUT = ROOT / "data" / "chunks" / f"{BOT_NAME}.jsonl"  # --dry-run 때 조각을 여기에
VEC_CACHE = ROOT / "data" / "chunks" / f"{BOT_NAME}.vec.jsonl"  # 임베딩 캐시 (멈춰도 이어서)

# ── 색인 ──
# 조각은 Postgres chatbot.chunk에 (bot = BOT_NAME). 자르기 · 글 다듬기를 바꾸면 버전을 올린다
CHUNK_VERSION = 1
EMBED_MODEL = "intfloat/multilingual-e5-large"  # 1024차원, 512토큰까지. 글 앞에 "passage: " / "query: "를 붙여야 함
PASSAGE_PREFIX = "passage: "
QUERY_PREFIX = "query: "
CHUNK_SIZE = 400
CHUNK_OVERLAP = 50
TITLE_PREFIX = True  # 조각 앞에 "[문서 제목]" 한 줄 (file_name에서 doc_id · .pdf를 뺀 것)
MIN_PAGES_FOR_REPEAT = 5  # 이보다 쪽이 적은 문서는 머리말 · 꼬리말 지우기를 안 한다 (짧은 문서에서 내용 줄이 지워짐)
