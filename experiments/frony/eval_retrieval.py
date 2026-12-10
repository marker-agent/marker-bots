"""임베딩 · 리랭커 비교 실험 (FronyAI/ko-multisource-retrieval-dataset).

데이터 받기 (레포 맨 위에서, data/는 git 제외):
    hf download FronyAI/ko-multisource-retrieval-dataset --repo-type dataset --local-dir data/frony

실행 예:
    python experiments/frony/eval_retrieval.py                       # 기본 후보 전부
    python experiments/frony/eval_retrieval.py --models ko-sroberta e5-small --rerankers none

방식
- stage1 valid만 쓴다 (stage2에는 dataset 열이 없어 금융법률을 확실히 걸러낼 수 없음).
- 출처마다 질문을 --per-source개 뽑고, 뽑힌 질문들의 정답 문단을 모두 모아 검색 대상(코퍼스)으로 쓴다.
  → 질문 하나는 코퍼스 전체(기본 설정에서 약 1,100개) 중에서 자기 정답 문단을 찾아야 한다.
- 지표: hit@1, hit@5, hit@10, MRR@10 (전체 + 출처별).
- 리랭커: 기준 임베딩의 top-N을 다시 매겨 같은 지표를 잰다 (CPU에서 느려서 질문 수를 줄여 씀).
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]
DATA = ROOT / "data" / "frony"
OUT = DATA / "results"
CACHE = DATA / "cache"

# 실험한 12/2에는 W6 시험이 법률이라 뺐다. 12/9에 W6 장르는 바뀌었지만 예전 결과와 비교하려고 그대로 뺀다.
BANNED = {"AI허브_금융법률"}
# RAG 검색(질문 → 긴 문단)과 성격이 다른 출처
SKIP = {"klue-nli", "klue-sts", "kakao-nli", "kakao-sts", "AI허브_추상요약", "AI허브_이벤트"}

# 이름: (HF 모델, 질문 앞에 붙일 말, 문단 앞에 붙일 말)
MODELS = {
    "ko-sroberta": ("jhgan/ko-sroberta-multitask", "", ""),          # 팀 기준 (common/rag_common.py)
    "e5-small": ("intfloat/multilingual-e5-small", "query: ", "passage: "),
    "e5-base": ("intfloat/multilingual-e5-base", "query: ", "passage: "),
    "bge-m3": ("BAAI/bge-m3", "", ""),
    "kure-v1": ("nlpai-lab/KURE-v1", "", ""),
}
RERANKERS = {
    "bge-reranker-v2-m3": "BAAI/bge-reranker-v2-m3",
    "bge-reranker-v2-m3-ko": "dragonkue/bge-reranker-v2-m3-ko",
}


def load_eval(per_source: int, seed: int) -> pd.DataFrame:
    df = pd.read_parquet(DATA / "stage1" / "valid-00000-of-00001.parquet")
    df = df[~df.dataset.isin(BANNED | SKIP)]
    assert not df.dataset.isin(BANNED).any()
    # 출처마다 최대 per_source개 (적은 출처는 전부)
    df = df.sample(frac=1, random_state=seed).groupby("dataset").head(per_source)
    return df.sort_values("dataset", kind="stable").reset_index(drop=True)


def metrics(ranks: list[int | None]) -> dict:
    """ranks: 정답 순위(1부터), 못 찾으면 None. MRR은 @10."""
    r = np.array([x if x is not None else 10**9 for x in ranks])
    return {
        "n": len(r),
        "hit@1": float((r <= 1).mean()),
        "hit@5": float((r <= 5).mean()),
        "hit@10": float((r <= 10).mean()),
        "mrr@10": float(np.where(r <= 10, 1.0 / r, 0.0).mean()),
    }


def report(df: pd.DataFrame, ranks: list) -> dict:
    out = {"all": metrics(ranks)}
    for src, idx in df.groupby("dataset").groups.items():
        out[src] = metrics([ranks[i] for i in idx])
    return out


def embed(name: str, texts: list[str], prefix: str, kind: str, tag: str, batch: int) -> np.ndarray:
    from sentence_transformers import SentenceTransformer

    path = CACHE / f"{name}-{kind}-{tag}.npy"
    if path.exists():
        return np.load(path)
    model = SentenceTransformer(MODELS[name][0], device="cpu")
    vec = model.encode([prefix + t for t in texts], batch_size=batch, normalize_embeddings=True,
                       show_progress_bar=True, convert_to_numpy=True)
    CACHE.mkdir(parents=True, exist_ok=True)
    np.save(path, vec)
    return vec


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--models", nargs="+", default=list(MODELS))
    ap.add_argument("--rerankers", nargs="+", default=list(RERANKERS), help="none 이면 건너뜀")
    ap.add_argument("--base", default="ko-sroberta", help="리랭커가 다시 매길 후보를 뽑는 임베딩")
    ap.add_argument("--per-source", type=int, default=100)
    ap.add_argument("--rerank-per-source", type=int, default=20)
    ap.add_argument("--rerank-top", type=int, default=20)
    ap.add_argument("--seed", type=int, default=20261202)
    ap.add_argument("--batch", type=int, default=16)
    args = ap.parse_args()

    df = load_eval(args.per_source, args.seed)
    corpus = sorted(set(df.passage))
    pid = {p: i for i, p in enumerate(corpus)}
    gold = np.array([pid[p] for p in df.passage])
    queries = df["query"].tolist()
    tag = f"s{args.seed}-n{args.per_source}"
    print(f"질문 {len(df)}개 · 코퍼스 {len(corpus)}개 · 출처 {df.dataset.nunique()}종")
    print(df.dataset.value_counts().to_string(), "\n")

    results: dict = {"config": vars(args) | {"n_queries": len(df), "n_corpus": len(corpus),
                                            "sources": sorted(df.dataset.unique())},
                     "embedding": {}, "rerank": {}}
    top_by_model: dict[str, np.ndarray] = {}

    for name in args.models:
        _, qp, pp = MODELS[name]
        t0 = time.time()
        P = embed(name, corpus, pp, "p", tag, args.batch)
        Q = embed(name, queries, qp, "q", tag, args.batch)
        scores = Q @ P.T
        top = np.argsort(-scores, axis=1)[:, : max(10, args.rerank_top)]
        top_by_model[name] = top
        ranks = [(int(np.where(top[i] == gold[i])[0][0]) + 1) if gold[i] in top[i] else None
                 for i in range(len(df))]
        results["embedding"][name] = report(df, ranks) | {"model": MODELS[name][0],
                                                          "sec": round(time.time() - t0, 1)}
        m = results["embedding"][name]["all"]
        print(f"[{name}] hit@1 {m['hit@1']:.3f} hit@5 {m['hit@5']:.3f} hit@10 {m['hit@10']:.3f} "
              f"MRR {m['mrr@10']:.3f} ({time.time() - t0:.0f}s)")

    rerankers = [r for r in args.rerankers if r != "none"]
    if rerankers and args.base in top_by_model:
        from sentence_transformers import CrossEncoder

        sub = df.groupby("dataset").head(args.rerank_per_source).index.to_numpy()
        sdf = df.loc[sub].reset_index(drop=True)
        cand = top_by_model[args.base][sub, : args.rerank_top]
        base_ranks = [(int(np.where(cand[j] == gold[i])[0][0]) + 1) if gold[i] in cand[j] else None
                      for j, i in enumerate(sub)]
        results["rerank"]["_base"] = report(sdf, base_ranks) | {"model": args.base}
        for rname in rerankers:
            t0 = time.time()
            ce = CrossEncoder(RERANKERS[rname], device="cpu", max_length=512)
            pairs = [(queries[i], corpus[c]) for j, i in enumerate(sub) for c in cand[j]]
            s = np.asarray(ce.predict(pairs, batch_size=args.batch, show_progress_bar=True))
            s = s.reshape(len(sub), args.rerank_top)
            order = np.take_along_axis(cand, np.argsort(-s, axis=1), axis=1)
            ranks = [(int(np.where(order[j] == gold[i])[0][0]) + 1) if gold[i] in order[j] else None
                     for j, i in enumerate(sub)]
            results["rerank"][rname] = report(sdf, ranks) | {"model": RERANKERS[rname],
                                                             "sec": round(time.time() - t0, 1)}
            b, m = results["rerank"]["_base"]["all"], results["rerank"][rname]["all"]
            print(f"[{args.base} top{args.rerank_top} → {rname}] hit@1 {b['hit@1']:.3f}→{m['hit@1']:.3f} "
                  f"MRR {b['mrr@10']:.3f}→{m['mrr@10']:.3f} ({time.time() - t0:.0f}s)")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"{datetime.now():%Y%m%d-%H%M}-{tag}.json"
    path.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {path}")


if __name__ == "__main__":
    main()
