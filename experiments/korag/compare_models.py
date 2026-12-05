"""korag 행정 튜닝 82문항으로 임베딩 · 리랭커 최종 비교 (LLM 안 부름).

Frony 1차 선별(experiments/frony)에서 남은 후보를 실제 봇과 같은 조각으로 다시 잰다.
- 문서 · 조각: korag-admin/ingest.py와 같음 (행정 PDF 108개, 1000자 · 겹침 100, page는 1부터)
- 질문: splits.json의 tune 82개만. test 28개는 설정을 확정한 뒤에만 연다 (--part test)
- 정답: (정답 파일, 정답 쪽) 중 하나라도 맞으면 hit (korag-admin/evaluate.py와 같은 기준)

재는 것
1) 임베딩만 (dense)       : top-K에서 hit@1 · hit@5 · hit@20(후보 천장) · MRR@20
2) 임베딩 + BM25 (hybrid) : 벡터 20 + BM25 20 → RRF → 20개 (v2와 같은 후보 만드는 법)
3) 리랭커                 : --rerank-bases 임베딩의 hybrid 후보 20개를 다시 매김 (v2와 같음)

데이터: python korag-admin/fetch_korag.py 로 받은 data/korag/ (git 제외)
실행 (레포 맨 위에서):
    python experiments/korag/compare_models.py
    python experiments/korag/compare_models.py --models ko-sroberta e5-small --rerankers none
    python experiments/korag/compare_models.py --models kure-v1 --rerank-bases kure-v1 --rerank-on dense   # BM25 없이 리랭커
결과: data/korag-compare/results/<시각>-<part>.json, 임베딩 · 리랭커 점수는 data/korag-compare/cache/에 저장해
      다시 돌리면 건너뛴다. 캐시 이름에 조각 · 질문 내용의 해시가 들어가서 데이터가 바뀌면 새로 만든다.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "korag-admin"))
import lab  # noqa: E402  korag-admin 설정 · 질문 · BM25를 그대로 쓴다 (봇과 같은 기준)

OUT = ROOT / "data" / "korag-compare"
CACHE = OUT / "cache"

# 이름: (HF 모델, 질문 앞에 붙일 말, 조각 앞에 붙일 말)
MODELS = {
    "ko-sroberta": ("jhgan/ko-sroberta-multitask", "", ""),        # 지금 봇 (기준)
    "e5-small": ("intfloat/multilingual-e5-small", "query: ", "passage: "),
    "bge-m3": ("BAAI/bge-m3", "", ""),
    "kure-v1": ("nlpai-lab/KURE-v1", "", ""),
}
RERANKERS = {
    "ko-reranker": "Dongjin-kr/ko-reranker",                        # 지금 봇 (기준)
    "bge-reranker-v2-m3-ko": "dragonkue/bge-reranker-v2-m3-ko",
}
TOP = lab.CANDIDATES  # 20


def digest(*parts) -> str:
    h = hashlib.sha1()
    for p in parts:
        h.update(json.dumps(p, ensure_ascii=False, sort_keys=True).encode("utf-8"))
        h.update(b"\x00")
    return h.hexdigest()[:12]


# ── 조각 (ingest.py와 같은 방법) ──────────────────────────
def load_chunks() -> list[dict]:
    pdfs = lab.admin_pdfs()
    key = digest(sorted((n, p.stat().st_size) for n, p in pdfs.items()), lab.CHUNK_SIZE, lab.CHUNK_OVERLAP)
    path = CACHE / f"chunks-{key}.json"
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))

    from langchain_community.document_loaders import PyPDFLoader
    from langchain_text_splitters import RecursiveCharacterTextSplitter

    splitter = RecursiveCharacterTextSplitter(chunk_size=lab.CHUNK_SIZE, chunk_overlap=lab.CHUNK_OVERLAP)
    chunks, failed = [], []
    for n, (name, p) in enumerate(pdfs.items(), 1):
        try:
            pages = PyPDFLoader(str(p)).load()
        except Exception as e:
            failed.append(name)
            print(f"  건너뜀 {name}: {str(e)[:100]}", flush=True)
            continue
        for pg in pages:
            page_no = pg.metadata["page"] + 1
            for i, text in enumerate(splitter.split_text(pg.page_content), 1):
                if text.strip():
                    chunks.append({"id": f"{p.stem[:40]}-p{page_no}-c{i}", "source": name,
                                   "page": page_no, "text": text})
        if n % 20 == 0:
            print(f"  읽음 {n}/{len(pdfs)}  조각 {len(chunks)}", flush=True)
    seen: dict[str, int] = {}  # 같은 id는 뒤에 번호 (ingest.py와 같은 규칙, 리랭커 캐시 키가 겹치지 않게)
    for c in chunks:
        if c["id"] in seen:
            seen[c["id"]] += 1
            c["id"] = f"{c['id']}-{seen[c['id']]}"
        else:
            seen[c["id"]] = 0
    CACHE.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(chunks, ensure_ascii=False), encoding="utf-8")
    print(f"PDF {len(pdfs)}개 → 조각 {len(chunks)}개 (실패 {len(failed)})", flush=True)
    return chunks


# ── 임베딩 ────────────────────────────────────────────
def embed(name: str, texts: list[str], prefix: str, kind: str, max_len: int, batch: int) -> np.ndarray:
    model_id = MODELS[name][0]
    path = CACHE / f"{name}-{kind}-L{max_len}-{digest(model_id, prefix, texts)}.npy"
    if path.exists():
        return np.load(path)
    from sentence_transformers import SentenceTransformer

    model = SentenceTransformer(model_id, device="cpu")
    model.max_seq_length = min(max_len, model.max_seq_length or max_len)
    vec = model.encode([prefix + t for t in texts], batch_size=batch, normalize_embeddings=True,
                       show_progress_bar=kind == "p", convert_to_numpy=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.save(path, vec)
    return vec


# ── 리랭커 점수 (질문 id, 조각 id)마다 저장해 겹치는 후보는 한 번만 계산 ─────
def rerank_scores(rname: str, pairs: list[tuple[str, str, str, str]], batch: int) -> dict:
    """pairs: (질문 id, 조각 id, 질문, 조각 내용). 돌려주는 값: {"qid|cid": 점수}."""
    path = CACHE / f"rerank-{rname}.json"
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    todo = [p for p in pairs if f"{p[0]}|{p[1]}" not in saved]
    if todo:
        from sentence_transformers import CrossEncoder

        ce = CrossEncoder(RERANKERS[rname], device="cpu", max_length=512)
        step = 64  # 중간에 끊겨도 앞에 계산한 건 남게 조금씩 저장
        for s in range(0, len(todo), step):
            part = todo[s : s + step]
            sc = ce.predict([(q, t) for _, _, q, t in part], batch_size=batch)
            for (qid, cid, _, _), v in zip(part, sc):
                saved[f"{qid}|{cid}"] = float(v)
            CACHE.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(saved), encoding="utf-8")
            print(f"    {rname} {min(s + step, len(todo))}/{len(todo)}", flush=True)
    return saved


# ── 지표 ──────────────────────────────────────────────
def first_hit(order, chunks, q) -> int | None:
    targets = {(q["source"], p) for p in q["pages"]}
    for r, c in enumerate(order, 1):
        if (chunks[c]["source"], chunks[c]["page"]) in targets:
            return r
    return None


def metrics(ranks: list[int | None]) -> dict:
    n = len(ranks)
    r = np.array([x if x is not None else 10**9 for x in ranks])
    cnt = lambda k: int((r <= k).sum())  # noqa: E731
    return {
        "n": n,
        "hit@1": round(cnt(1) / n, 4), "hit@5": round(cnt(5) / n, 4), "hit@20": round(cnt(TOP) / n, 4),
        "mrr@20": round(float(np.where(r <= TOP, 1.0 / r, 0.0).mean()), 4),
        "count": f"hit@1 {cnt(1)}/{n} · hit@5 {cnt(5)}/{n} · hit@20 {cnt(TOP)}/{n}",
    }


def rrf(*lists, k: int = lab.RRF_K) -> list[int]:
    score: dict[int, float] = {}
    for lst in lists:
        for rank, c in enumerate(lst, 1):
            score[c] = score.get(c, 0.0) + 1 / (k + rank)
    return sorted(score, key=lambda c: -score[c])


def show(label: str, m: dict) -> None:
    print(f"  {label:<38} hit@1 {m['hit@1']:.3f}  hit@5 {m['hit@5']:.3f}  hit@20 {m['hit@20']:.3f}  "
          f"MRR {m['mrr@20']:.3f}", flush=True)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--part", default="tune", choices=["tune", "test"])
    ap.add_argument("--models", nargs="+", default=list(MODELS), choices=list(MODELS))
    ap.add_argument("--rerankers", nargs="+", default=list(RERANKERS), help="none 이면 건너뜀")
    ap.add_argument("--rerank-bases", nargs="+", default=["ko-sroberta", "kure-v1"],
                    help="리랭커가 다시 매길 후보를 만드는 임베딩")
    ap.add_argument("--rerank-on", nargs="+", default=["hybrid", "dense"], choices=["hybrid", "dense"],
                    help="리랭커 후보: hybrid(벡터+BM25 → RRF 20) · dense(벡터만 20)")
    ap.add_argument("--max-len", type=int, default=512, help="임베딩 최대 토큰 (bge-m3 · KURE 기본 8192는 CPU에서 너무 느림)")
    ap.add_argument("--batch", type=int, default=16)
    args = ap.parse_args()

    if args.part == "test":
        print("주의: 시험용 28문항이에요. 설정을 확정한 뒤 한 번만 여세요.", flush=True)
    missing = lab.check_sources()
    if missing:
        print(f"경고: 저장한 PDF에 없는 정답 파일 {len(missing)}개: {missing[:3]}", flush=True)
    qs = lab.split_questions(args.part)
    chunks = load_chunks()
    texts = [c["text"] for c in chunks]
    queries = [q["question"]["content"] for q in qs]
    print(f"{args.part} 질문 {len(qs)}개 · 조각 {len(chunks)}개\n", flush=True)

    # BM25는 임베딩과 상관없으니 한 번만
    from langchain_core.documents import Document

    bm = lab.BM25([Document(page_content=t, metadata={"i": i}) for i, t in enumerate(texts)])
    bm_top = [[d.metadata["i"] for d in bm.search(q, TOP)] for q in queries]

    res: dict = {"config": vars(args) | {"n_queries": len(qs), "n_chunks": len(chunks),
                                        "chunk_size": lab.CHUNK_SIZE, "chunk_overlap": lab.CHUNK_OVERLAP,
                                        "models": {k: MODELS[k][0] for k in args.models},
                                        "rerankers": {k: v for k, v in RERANKERS.items() if k in args.rerankers}},
                 "bm25": metrics([first_hit(o, chunks, q) for o, q in zip(bm_top, qs)]),
                 "dense": {}, "hybrid": {}, "rerank": {}, "per_question": {q["id"]: {} for q in qs}}
    show("BM25만", res["bm25"])

    hybrid_by: dict[str, list[list[int]]] = {}
    dense_by: dict[str, list[list[int]]] = {}
    for name in args.models:
        _, qp, pp = MODELS[name]
        t0 = time.time()
        print(f"[{name}] 임베딩 중…", flush=True)
        P = embed(name, texts, pp, "p", args.max_len, args.batch)
        Q = embed(name, queries, qp, "q", args.max_len, args.batch)
        dense = np.argsort(-(Q @ P.T), axis=1)[:, :TOP].tolist()
        hybrid = [rrf(d, b)[:TOP] for d, b in zip(dense, bm_top)]
        hybrid_by[name] = hybrid
        dense_by[name] = dense
        dr = [first_hit(o, chunks, q) for o, q in zip(dense, qs)]
        hr = [first_hit(o, chunks, q) for o, q in zip(hybrid, qs)]
        res["dense"][name] = metrics(dr) | {"sec": round(time.time() - t0)}
        res["hybrid"][name] = metrics(hr)
        for q, a, b in zip(qs, dr, hr):
            res["per_question"][q["id"]][f"dense:{name}"] = a
            res["per_question"][q["id"]][f"hybrid:{name}"] = b
        show(f"{name} (dense)", res["dense"][name])
        show(f"{name} + BM25 (hybrid)", res["hybrid"][name])

    rerankers = [r for r in args.rerankers if r != "none"]
    jobs = [(base, kind, rname) for base in args.rerank_bases if base in hybrid_by
            for kind in args.rerank_on for rname in rerankers]
    for base, kind, rname in jobs:
        cands = hybrid_by[base] if kind == "hybrid" else dense_by[base]
        t0 = time.time()
        print(f"[{base} {kind} 20 → {rname}] 리랭크 중…", flush=True)
        pairs = [(q["id"], chunks[c]["id"], queries[i], texts[c]) for i, q in enumerate(qs) for c in cands[i]]
        sc = rerank_scores(rname, pairs, args.batch)
        order = [sorted(cands[i], key=lambda c: -sc[f"{q['id']}|{chunks[c]['id']}"]) for i, q in enumerate(qs)]
        rr = [first_hit(o, chunks, q) for o, q in zip(order, qs)]
        key = f"{base}→{rname}" if kind == "hybrid" else f"{base}(BM25 없이)→{rname}"
        res["rerank"][key] = metrics(rr) | {"sec": round(time.time() - t0)}
        for q, a in zip(qs, rr):
            res["per_question"][q["id"]][f"rerank:{key}"] = a
        show(key, res["rerank"][key])

    OUT.joinpath("results").mkdir(parents=True, exist_ok=True)
    path = OUT / "results" / f"{datetime.now():%Y%m%d-%H%M}-{args.part}.json"
    path.write_text(json.dumps(res, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {path}")


if __name__ == "__main__":
    main()
