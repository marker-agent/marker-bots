"""공공 봇 (v-public-temp1) 설정을 한곳에. 이름의 번호는 임시예요 (나중에 팀에서 정함).

공공 봇: 민원인 말을 행정 용어로 바꿔 찾고, 리랭커로 고르고, 근거 번호를 붙여 답한다.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
BOT_NAME = "v-public-temp1"
DOMAIN = "public"

# ── 문서 · 시험지 (팀 HF에서 받은 것, data/는 git 제외) ──
PDF_DIR = ROOT / "data" / "hf" / "marker-rag-dec2026-public" / "pdfs"
EXAM = ROOT / "data" / "hf" / "marker-exam-tuning" / "week1" / "public.jsonl"
OCR_CACHE = ROOT / "data" / "ocr-cache" / "dec2026-public"  # 계산기 봇과 같은 OCR 결과를 같이 씀

# ── 색인 ──
CHROMA_DIR = ROOT / ".chroma" / "dec2026-public-temp1-kure"
COLLECTION = "dec2026-public-temp1-kure"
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
