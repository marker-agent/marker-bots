"""계산기 봇 (v-public-temp2) 설정을 한곳에. 이름의 번호는 임시예요 (나중에 팀에서 정함).

손잡이는 TERSE 하나만 바꿔서 실험해요. 나머지(프롬프트 · 모델 · 청크 · 검색)는 고정.
"""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-public-temp2"
DOMAIN = "public"

# ── 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외) ──
PDF_DIR = ROOT / "data" / "hf" / "marker-rag-dec2026-public" / "pdfs"
EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / "public.jsonl"
OCR_CACHE = ROOT / "data" / "ocr-cache" / "dec2026-public"

# ── 색인 ──
CHROMA_DIR = ROOT / ".chroma" / "dec2026-public-calc-kure"
COLLECTION = "dec2026-public-calc-kure"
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

# ── 실험 손잡이 ──
# 1 = 숫자만 (기본), 0 = 숫자 + 자료에서 그대로 옮긴 근거 한 줄
TERSE = os.getenv("TERSE", "1") != "0"
