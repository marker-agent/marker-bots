"""금융 공통 30문항으로 임베딩 · BM25 · 리랭커 비교 (LLM 안 부름).

korag(행정)에서 "강한 임베딩에 BM25를 섞으면 hit@1이 떨어졌다"가
숫자가 많은 금융 문서에서도 그런지 확인한다 (영동님 요청 12/4).

- 문서 · 조각: common/ingest.py와 같음 (금융 PDF 10개, 1000자 · 겹침 0, chunk_id f07-p7-c1, page는 1부터)
- 질문: questions_finance.jsonl 공통 30개 (시험 30은 이 파일에 없음)
- 정답: (target_file_name, target_page_no) 쪽 조각이 k등 안에 있으면 hit (ingest.py --check와 같은 기준)
- 단계 · BM25 · RRF · 리랭커는 compare_models.py와 같은 함수를 쓴다

실행 (레포 맨 위에서):
    python experiments/korag/compare_finance.py
    python experiments/korag/compare_finance.py --data-dir <다른 위치>/data/allganize/finance
결과: data/finance-compare/results/<시각>.json, 캐시는 data/finance-compare/cache/
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import compare_models as cm  # noqa: E402

ROOT = cm.ROOT
OUT = ROOT / "data" / "finance-compare"
cm.CACHE = OUT / "cache"  # 임베딩 · 리랭커 캐시를 korag와 따로 둔다
CHUNK_SIZE, CHUNK_OVERLAP = 1000, 0  # common/rag_common.py와 같게


def load_chunks(data_dir: Path) -> list[dict]:
    from langchain_community.document_loaders import PyPDFLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    rows = list(csv.DictReader(open(data_dir / "documents_finance.csv", encoding="utf-8")))
    key = cm.digest([(r["doc_no"], r["file_name"], (data_dir / "pdfs" / r["file_name"]).stat().st_size) for r in rows],
                    CHUNK_SIZE, CHUNK_OVERLAP)
    path = cm.CACHE / f"chunks-{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    splitter = RecursiveCharacterTextSplitter(chunk_size=CHUNK_SIZE, chunk_overlap=CHUNK_OVERLAP)
    chunks = []
    for r in rows:
        for pg in PyPDFLoader(str(data_dir / "pdfs" / r["file_name"])).load():
            page_no = pg.metadata["page"] + 1
            for i, text in enumerate(splitter.split_text(pg.page_content), 1):
                if text.strip():
                    chunks.append({"id": f"{r['doc_no']}-p{page_no}-c{i}", "source": r["file_name"],
                                   "page": page_no, "text": text})
    cm.CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    return chunks


def by_type(ranks, qs) -> dict:
    out = {}
    for t in sorted({q["context_type"] for q in qs}):
        idx = [i for i, q in enumerate(qs) if q["context_type"] == t]
        out[t] = cm.metrics([ranks[i] for i in idx])
    return out


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--data-dir", type=Path, default=ROOT / "data" / "allganize" / "finance")
    ap.add_argument("--models", nargs="+", default=["ko-sroberta", "kure-v1"], choices=list(cm.MODELS))
    ap.add_argument("--rerankers", nargs="+", default=["bge-reranker-v2-m3-ko"], help="none 이면 건너뜀")
    ap.add_argument("--rerank-bases", nargs="+", default=["kure-v1"])
    ap.add_argument("--max-len", type=int, default=512)
    ap.add_argument("--batch", type=int, default=16)
    args = ap.parse_args()

    qs = [json.loads(line) for line in open(args.data_dir / "questions_finance.jsonl", encoding="utf-8")]
    for q in qs:  # first_hit()이 쓰는 모양으로 (정답 쪽 하나)
        q["id"], q["source"], q["pages"] = q["qid"], q["target_file_name"], [int(q["target_page_no"])]
    chunks = load_chunks(args.data_dir)
    texts = [c["text"] for c in chunks]
    queries = [q["question"] for q in qs]
    print(f"금융 공통 질문 {len(qs)}개 · 조각 {len(chunks)}개\n", flush=True)

    from langchain_core.documents import Document

    bm = cm.lab.BM25([Document(page_content=t, metadata={"i": i}) for i, t in enumerate(texts)])
    bm_top = [[d.metadata["i"] for d in bm.search(q, cm.TOP)] for q in queries]
    bmr = [cm.first_hit(o, chunks, q) for o, q in zip(bm_top, qs)]
    res: dict = {"config": vars(args) | {"data_dir": str(args.data_dir), "n_queries": len(qs), "n_chunks": len(chunks),
                                        "chunk_size": CHUNK_SIZE, "chunk_overlap": CHUNK_OVERLAP},
                 "results": {"BM25만": cm.metrics(bmr) | {"by_type": by_type(bmr, qs)}},
                 "per_question": {q["id"]: {"type": q["context_type"]} for q in qs}}
    cm.show("BM25만", res["results"]["BM25만"])

    cands_by: dict[str, dict[str, list[list[int]]]] = {}
    for name in args.models:
        _, qp, pp = cm.MODELS[name]
        t0 = time.time()
        P = cm.embed(name, texts, pp, "p", args.max_len, args.batch)
        Q = cm.embed(name, queries, qp, "q", args.max_len, args.batch)
        dense = np.argsort(-(Q @ P.T), axis=1)[:, : cm.TOP].tolist()
        hybrid = [cm.rrf(d, b)[: cm.TOP] for d, b in zip(dense, bm_top)]
        cands_by[name] = {"dense": dense, "hybrid": hybrid}
        for kind, label in (("dense", name), ("hybrid", f"{name} + BM25")):
            r = [cm.first_hit(o, chunks, q) for o, q in zip(cands_by[name][kind], qs)]
            res["results"][label] = cm.metrics(r) | {"by_type": by_type(r, qs), "sec": round(time.time() - t0)}
            for q, a in zip(qs, r):
                res["per_question"][q["id"]][label] = a
            cm.show(label, res["results"][label])

    rerankers = [r for r in args.rerankers if r != "none"]
    for base in [b for b in args.rerank_bases if b in cands_by]:
        for kind, label in (("dense", base), ("hybrid", f"{base} + BM25")):
            for rname in rerankers:
                t0 = time.time()
                cands = cands_by[base][kind]
                pairs = [(q["id"], chunks[c]["id"], queries[i], texts[c]) for i, q in enumerate(qs) for c in cands[i]]
                sc = cm.rerank_scores(rname, pairs, args.batch)
                order = [sorted(cands[i], key=lambda c: -sc[f"{q['id']}|{chunks[c]['id']}"]) for i, q in enumerate(qs)]
                r = [cm.first_hit(o, chunks, q) for o, q in zip(order, qs)]
                key = f"{label} → {rname}"
                res["results"][key] = cm.metrics(r) | {"by_type": by_type(r, qs), "sec": round(time.time() - t0)}
                for q, a in zip(qs, r):
                    res["per_question"][q["id"]][key] = a
                cm.show(key, res["results"][key])

    print("\n유형별 hit@1")
    for label, m in res["results"].items():
        t = m["by_type"]
        print(f"  {label:<40} " + " / ".join(f"{k} {t[k]['hit@1']:.2f}" for k in sorted(t)), flush=True)

    (OUT / "results").mkdir(parents=True, exist_ok=True)
    path = OUT / "results" / f"{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {path}")


if __name__ == "__main__":
    main()
