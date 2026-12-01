"""v1 공통 RAG 설정과 도구.

팀원 모두가 같은 문서 · 같은 자르기 · 같은 임베딩을 쓰도록 값을 한곳에 모아 둔다.
- 넣기: common/ingest.py 가 이 설정으로 Chroma를 만든다.
- 꺼내기: 각자 만드는 v1 봇은 load_store()로 같은 Chroma를 연다.

임베딩을 바꾸면 Chroma를 다시 만들어야 한다 (넣을 때와 찾을 때 모델이 같아야 하니까).
그래서 저장 폴더 이름에 임베딩 종류를 붙여 섞이지 않게 한다.
"""

from __future__ import annotations

import json
from pathlib import Path

from langchain_chroma import Chroma

# ── 위치 ──────────────────────────────────────────────
ROOT = Path(__file__).resolve().parent.parent           # 레포 맨 위
DATA_DIR = ROOT / "data" / "allganize" / "finance"      # hf download 받은 곳 (git 제외)
CHROMA_ROOT = ROOT / ".chroma"                          # 벡터 저장소 (git 제외)

# ── v1 공통 설정 (바꾸면 팀 전체가 다시 넣어야 함) ─────────
DOMAIN = "finance"
CHUNK_SIZE = 1000
CHUNK_OVERLAP = 0

# 임베딩 후보. 팀이 하나로 정하면 DEFAULT_EMBEDDING만 바꾼다.
#  - hf: 내 PC에서 돌아가는 무료 한국어 임베딩 (API 키 필요 없음, 처음 한 번 모델을 받음)
#  - openai: 수업에서 쓴 OpenAI 임베딩 (OPENAI_API_KEY 필요, 유료)
EMBEDDINGS = {
    "hf": "jhgan/ko-sroberta-multitask",
    "openai": "text-embedding-3-small",
}
DEFAULT_EMBEDDING = "hf"


def collection_name(embedding: str) -> str:
    """임베딩마다 다른 이름을 써서 서로 섞이지 않게 한다."""
    return f"allganize-{DOMAIN}-v1-{embedding}"


def persist_dir(embedding: str) -> Path:
    return CHROMA_ROOT / collection_name(embedding)


def make_embeddings(embedding: str = DEFAULT_EMBEDDING):
    """임베딩 객체 만들기. 필요한 패키지는 고른 쪽만 불러온다."""
    if embedding == "hf":
        from langchain_huggingface import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(model_name=EMBEDDINGS["hf"])
    if embedding == "openai":
        from langchain_openai import OpenAIEmbeddings

        return OpenAIEmbeddings(model=EMBEDDINGS["openai"])
    raise ValueError(f"모르는 임베딩: {embedding} (hf 또는 openai)")


def load_store(embedding: str = DEFAULT_EMBEDDING) -> Chroma:
    """ingest.py로 만들어 둔 Chroma를 연다. v1 봇의 retrieve 노드에서 쓴다.

    예)
        store = load_store()
        retriever = store.as_retriever(search_kwargs={"k": 1})
    """
    path = persist_dir(embedding)
    if not path.exists():
        raise FileNotFoundError(f"{path} 가 없어요. 먼저 `python common/ingest.py --embedding {embedding}` 를 실행하세요.")
    return Chroma(
        collection_name=collection_name(embedding),
        embedding_function=make_embeddings(embedding),
        persist_directory=str(path),
    )


def read_manifest(embedding: str = DEFAULT_EMBEDDING) -> dict:
    """ingest.py가 남긴 기록(언제, 어떤 설정으로, 청크 몇 개)을 읽는다."""
    return json.loads((persist_dir(embedding) / "manifest.json").read_text(encoding="utf-8"))
