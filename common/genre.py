"""장르 고르기 (봇마다 4장르를 미리 색인해 두고, 쓸 때 하나를 고른다). 12/21 회의 결정.

- 봇마다 4장르(커머스 · 금융 · 공공 · 교육) 문서를 다 색인한다. 자르기 · 임베딩(봇별 약점)은 봇 폴더에 그대로.
- 장르는 GENRE 환경변수(.env 또는 `GENRE=finance python ...`)나 스크립트의 --genre로 고른다.
- 보험(`insurance` → `ins`)은 12/29 실손 가이드 봇용으로 따로 색인하는 장르라 `EXTRA`에 둔다 (봇 4장르 · `--genre all`에는 안 들어감).
- DB(chatbot.chunk)에는 장르 칸이 없다. 조각 id 앞 3글자(com · fin · pub · edu · ins)로 거른다 (`id like 'fin%'`).
  팀 조각 형식이 `<doc_id 소문자, -d 빼고>-p<쪽>-c<순서>`라서 앞 3글자가 곧 장르다 (FIN-D03 → fin03-p12-c1).
- 문서는 HF `marker-agent/marker-rag-dec2026-<장르>`, 튜닝 시험지는 `marker-exam-tuning/week1/<장르>.jsonl`.

파이썬 기본 기능만 쓴다 (키 · 라이브러리 없이 테스트).
"""

from __future__ import annotations

import os
import re
from pathlib import Path
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parent.parent

# 장르 → 조각 id 앞부분 (documents.csv doc_id 앞부분을 소문자로: COM-D01 → com01)
GENRES = {"commerce": "com", "finance": "fin", "public": "pub", "education": "edu"}
# 장르 → 한글 이름 (봇 프롬프트 · 화면에 넣음)
NAMES = {"commerce": "커머스", "finance": "금융", "public": "공공", "education": "교육"}
# 봇 4장르 밖에서 따로 색인하는 장르 (all에 안 들어감, --genre 선택지에도 없음)
EXTRA = {"insurance": "ins"}
EXTRA_NAMES = {"insurance": "보험"}


def load_env(path: Path = ROOT / ".env") -> None:
    """.env를 환경변수로 (이미 있는 값은 그대로). config가 import될 때 GENRE를 읽으므로 그 전에 불러야 한다.

    python-dotenv가 없으면(테스트 · CI) 건너뛴다.
    """
    try:
        from dotenv import load_dotenv
    except ImportError:
        return
    load_dotenv(path, override=False)


load_env()  # bot.py의 load_dotenv보다 config import가 먼저라서 여기서 .env의 GENRE를 읽어 둔다


def check(genre: str) -> str:
    if genre not in GENRES and genre not in EXTRA:
        raise ValueError(f"GENRE는 {(*GENRES, *EXTRA)} 중 하나: {genre!r}")
    return genre


def from_env(default: str) -> str:
    """GENRE 환경변수, 없으면 봇의 기본 장르."""
    return check(os.getenv("GENRE") or default)


def paths(genre: str, root: Path = ROOT) -> SimpleNamespace:
    """장르별 문서 · 시험지 · OCR 캐시 위치 (data/는 git 제외)."""
    doc_dir = root / "data" / "hf" / f"marker-rag-dec2026-{check(genre)}"
    return SimpleNamespace(
        DOC_DIR=doc_dir,
        PDF_DIR=doc_dir / "pdfs",
        DOCS_CSV=doc_dir / "documents.csv",
        EXAM=root / "data" / "hf" / "marker-exam-tuning" / "week1" / f"{genre}.jsonl",
        OCR_CACHE=root / "data" / "ocr-cache" / f"dec2026-{genre}",
    )


def id_prefix(genre: str) -> str:
    return {**GENRES, **EXTRA}[check(genre)]


def id_like(genre: str) -> str:
    """SQL `id like %s`에 넣을 값: 'fin%'."""
    return id_prefix(genre) + "%"


def genre_of(chunk_id: str) -> str | None:
    """'fin03-p12-c1' → 'finance' (모르는 앞부분이면 None)."""
    head = re.match(r"[a-z]+", chunk_id or "")
    return next((g for g, p in {**GENRES, **EXTRA}.items() if head and head.group() == p), None)


def add_arg(parser, allow_all: bool = False) -> None:
    """argparse에 --genre를 붙인다. allow_all이면 'all'(4장르 차례로)도 받는다."""
    choices = (*GENRES, "all") if allow_all else tuple(GENRES)
    parser.add_argument("--genre", choices=choices, help="장르 (기본 GENRE 환경변수" + (", all = 4장르 차례로)" if allow_all else ")"))


def chosen(arg: str | None, current: str) -> list[str]:
    """--genre 값 → 돌릴 장르 목록 (없으면 지금 장르, all이면 4개)."""
    if arg == "all":
        return list(GENRES)
    return [check(arg or current)]
