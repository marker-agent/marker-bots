"""v3 전용 KURE-v1 Chroma: 넣기와 열기.

공통 RAG(common/)가 아직 정해지지 않아서 common/은 건드리지 않고 v3 폴더 안에서 만든다.
조각은 common/ingest.py의 load_chunks()를 그대로 써서 v1 · v2와 똑같다 (1000자 · 겹침 0, chunk_id · source · page · domain).
바뀌는 것은 임베딩 하나: jhgan/ko-sroberta-multitask → nlpai-lab/KURE-v1.

넣기 (레포 맨 위에서, 한 번만. 처음에 모델 약 2.3GB를 받음):
    python v3-finance/kure_store.py
"""

from __future__ import annotations

import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "common"))

import rag_common as rc  # noqa: E402

MODEL = "nlpai-lab/KURE-v1"
# KURE-v1 기본 최대 길이는 8192. 금융 조각은 가장 긴 것이 약 700토큰이라 1024면 잘리는 조각이 없다
# (ko-sroberta는 128에서 잘려 조각 67%의 뒷부분이 빠졌다, PR #46)
MAX_SEQ_LENGTH = 1024
COLLECTION = f"allganize-{rc.DOMAIN}-v3-kure"
PERSIST_DIR = rc.CHROMA_ROOT / COLLECTION  # .chroma/ 아래라 git 제외


def make_embeddings():
    from langchain_huggingface import HuggingFaceEmbeddings

    emb = HuggingFaceEmbeddings(model_name=MODEL, encode_kwargs={"normalize_embeddings": True})
    emb._client.max_seq_length = MAX_SEQ_LENGTH
    return emb


def load_store():
    from langchain_chroma import Chroma

    if not PERSIST_DIR.exists():
        raise FileNotFoundError(f"{PERSIST_DIR} 가 없어요. 먼저 `python v3-finance/kure_store.py` 를 실행하세요.")
    return Chroma(collection_name=COLLECTION, embedding_function=make_embeddings(), persist_directory=str(PERSIST_DIR))


def build() -> None:
    from langchain_chroma import Chroma

    sys.path.insert(0, str(ROOT / "common"))
    from ingest import load_chunks

    if PERSIST_DIR.exists():
        shutil.rmtree(PERSIST_DIR)
    chunks = load_chunks(rc.DATA_DIR)
    print(f"조각 {len(chunks)}개 → {MODEL} (최대 {MAX_SEQ_LENGTH}토큰)")
    store = Chroma(collection_name=COLLECTION, embedding_function=make_embeddings(),
                   persist_directory=str(PERSIST_DIR), collection_metadata={"hnsw:space": "cosine"})
    for start in range(0, len(chunks), 64):
        part = chunks[start : start + 64]
        store.add_documents(part, ids=[d.id for d in part])
    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "domain": rc.DOMAIN, "chunk_size": rc.CHUNK_SIZE, "chunk_overlap": rc.CHUNK_OVERLAP,
        "embedding_model": MODEL, "max_seq_length": MAX_SEQ_LENGTH, "collection": COLLECTION, "chunks": len(chunks),
    }
    (PERSIST_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"저장: {PERSIST_DIR}")


if __name__ == "__main__":
    build()
