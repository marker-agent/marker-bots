"""v1 공통 넣기 스크립트: 금융 PDF 10개 → 1000자 조각 → metadata → Chroma.

실행 (레포 맨 위에서):
    hf download marker-agent/marker-rag-finance --repo-type dataset --local-dir data/allganize/finance
    python common/ingest.py              # Chroma 만들기 (이미 있으면 다시 만듦)
    python common/ingest.py --check      # 공통 평가 질문 30개로 "정답 쪽을 찾았나" 재기

하는 일 (수업 05 · 07과 같은 순서):
    1. documents_finance.csv에서 문서 목록(doc_no, file_name)을 읽는다
    2. PyPDFLoader로 PDF를 쪽마다 읽는다 → page metadata가 자동으로 붙는다 (0부터)
    3. 쪽마다 1000자씩 자른다 (겹침 0)
    4. 조각마다 metadata 4개를 붙인다: chunk_id · source · page(1부터) · domain
    5. 임베딩해서 Chroma에 저장한다 (조각 id = chunk_id)
"""

from __future__ import annotations

import argparse
import csv
import json
import shutil
import sys
from collections import Counter, defaultdict
from datetime import datetime
from pathlib import Path

from dotenv import load_dotenv
from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rag_common as rc  # noqa: E402


def load_chunks(data_dir: Path) -> list[Document]:
    """PDF를 읽고 잘라서 metadata를 붙인 조각 목록을 만든다."""
    splitter = RecursiveCharacterTextSplitter(chunk_size=rc.CHUNK_SIZE, chunk_overlap=rc.CHUNK_OVERLAP)
    rows = list(csv.DictReader(open(data_dir / "documents_finance.csv", encoding="utf-8")))

    chunks: list[Document] = []
    for row in rows:
        pdf_path = data_dir / "pdfs" / row["file_name"]
        pages = PyPDFLoader(str(pdf_path)).load()  # 쪽마다 Document 하나, metadata["page"]는 0부터

        for page_doc in pages:
            page_no = page_doc.metadata["page"] + 1  # Allganize target_page_no(1부터)와 맞춘다
            pieces = splitter.split_text(page_doc.page_content)
            for i, text in enumerate(pieces, start=1):
                if not text.strip():  # 그림만 있는 쪽은 글자가 없다 → 건너뜀
                    continue
                chunk_id = f"{row['doc_no']}-p{page_no}-c{i}"
                chunks.append(
                    Document(
                        id=chunk_id,
                        page_content=text,
                        metadata={
                            "chunk_id": chunk_id,
                            "source": row["file_name"],
                            "page": page_no,
                            "domain": rc.DOMAIN,
                        },
                    )
                )
        print(f"  {row['doc_no']} {row['file_name'][:40]:<40} {len(pages):>3}쪽")
    return chunks


def build(embedding: str, data_dir: Path) -> None:
    from langchain_chroma import Chroma

    out = rc.persist_dir(embedding)
    if out.exists():
        shutil.rmtree(out)  # 설정이 바뀌었을 수 있으니 항상 새로 만든다

    print(f"[1/2] PDF 읽고 자르기 ({rc.CHUNK_SIZE}자, 겹침 {rc.CHUNK_OVERLAP})")
    chunks = load_chunks(data_dir)
    print(f"      → 조각 {len(chunks)}개")

    print(f"[2/2] 임베딩({embedding}: {rc.EMBEDDINGS[embedding]}) → Chroma 저장")
    store = Chroma(
        collection_name=rc.collection_name(embedding),
        embedding_function=rc.make_embeddings(embedding),
        persist_directory=str(out),
    )
    batch = 200
    for start in range(0, len(chunks), batch):
        part = chunks[start : start + batch]
        store.add_documents(part, ids=[d.id for d in part])

    manifest = {
        "created_at": datetime.now().isoformat(timespec="seconds"),
        "domain": rc.DOMAIN,
        "chunk_size": rc.CHUNK_SIZE,
        "chunk_overlap": rc.CHUNK_OVERLAP,
        "embedding": embedding,
        "embedding_model": rc.EMBEDDINGS[embedding],
        "collection": rc.collection_name(embedding),
        "chunks": len(chunks),
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"      → 저장: {out}")


def check(embedding: str, data_dir: Path, ks: tuple[int, ...] = (1, 3, 5)) -> None:
    """공통 평가 질문(30개)으로 검색이 정답 쪽을 찾는지 잰다 (수업 07 03_Advanced_RAG 4번과 같은 생각).

    hit@k: 위에서 k개 안에 정답 파일의 정답 쪽 조각이 하나라도 있으면 맞음.
    v1은 k=1로 검색하니 hit@1이 v1 검색의 기준 점수다.
    """
    store = rc.load_store(embedding)
    questions = [json.loads(line) for line in open(data_dir / "questions_finance.jsonl", encoding="utf-8")]
    kmax = max(ks)

    hits = {k: 0 for k in ks}
    by_type: dict[str, Counter] = defaultdict(Counter)
    for q in questions:
        found = store.similarity_search(q["question"], k=kmax)
        target = (q["target_file_name"], int(q["target_page_no"]))
        ranks = [(d.metadata["source"], d.metadata["page"]) for d in found]
        by_type[q["context_type"]]["n"] += 1
        for k in ks:
            if target in ranks[:k]:
                hits[k] += 1
                by_type[q["context_type"]][k] += 1

    n = len(questions)
    print(f"검색 정확도 (질문 {n}개, 임베딩 {embedding})")
    print("  " + "  ".join(f"hit@{k} {hits[k] / n:.0%} ({hits[k]}/{n})" for k in ks))
    for ctype, c in sorted(by_type.items()):
        print(f"  {ctype:<10} " + "  ".join(f"hit@{k} {c[k] / c['n']:.0%}" for k in ks) + f"  (질문 {c['n']}개)")


def main() -> None:
    load_dotenv()  # OPENAI_API_KEY 등은 .env에서
    parser = argparse.ArgumentParser(description="v1 공통 넣기 스크립트")
    parser.add_argument("--embedding", choices=list(rc.EMBEDDINGS), default=rc.DEFAULT_EMBEDDING)
    parser.add_argument("--data-dir", type=Path, default=rc.DATA_DIR)
    parser.add_argument("--check", action="store_true", help="넣지 않고 검색 정확도만 잰다")
    args = parser.parse_args()

    if not (args.data_dir / "documents_finance.csv").exists():
        sys.exit(f"{args.data_dir} 에 데이터가 없어요. 먼저 hf download 로 받으세요 (README.md).")

    if args.check:
        check(args.embedding, args.data_dir)
    else:
        build(args.embedding, args.data_dir)
        check(args.embedding, args.data_dir)


if __name__ == "__main__":
    main()
