"""v2(ko-sroberta + BM25)와 v3(KURE-v1 + BM25) 검색 적중률을 금융 공통 30으로 나란히 잰다.

실행 (레포 맨 위에서, 먼저 python v3-finance/kure_store.py):
    python v3-finance/eval_retrieval.py

hit@k: 위에서 k개 안에 정답 파일의 정답 쪽 조각이 하나라도 있으면 맞음 (common/ingest.py --check와 같은 기준).
v2 · v3 모두 LLM에는 조각 1개만 넘기니 hit@1이 실제 봇 검색 점수예요.
참고 줄: 벡터만(ko-sroberta = v1, KURE-v1), BM25만.
"""

from __future__ import annotations

import importlib.util
import json
from collections import Counter, defaultdict
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
KS = (1, 3, 5)


def load_module(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def main() -> None:
    v2 = load_module("v2_retrieval", ROOT / "v2-finance" / "retrieval.py").HybridSearch()
    v3 = load_module("v3_retrieval", ROOT / "v3-finance" / "retrieval.py").HybridSearch()
    questions = [json.loads(line) for line in open(ROOT / "data/allganize/finance/questions_finance.jsonl", encoding="utf-8")]
    docs = v3.docs  # 조각은 v2 · v3가 같다 (chunk_id 같음)
    assert set(v2.docs) == set(v3.docs), "v2 · v3 조각이 다름"
    n = max(KS)
    runs = {
        "v1 ko-sroberta만": lambda q: v2.vector_ids(q, n),
        "KURE-v1만": lambda q: v3.vector_ids(q, n),
        "BM25(Kiwi)만": lambda q: v3.bm25_ids(q, n),
        "v2 ko-sroberta+BM25": lambda q: [d.id for d in v2.search(q, k=n)],
        "v3 KURE-v1+BM25": lambda q: [d.id for d in v3.search(q, k=n)],
    }
    hits = {name: defaultdict(Counter) for name in runs}
    first = {name: {} for name in runs}
    for name, run in runs.items():
        for q in questions:
            target = (q["target_file_name"], int(q["target_page_no"]))
            ranks = [(docs[i].metadata["source"], docs[i].metadata["page"]) for i in run(q["question"])]
            for ctype in ("전체", q["context_type"]):
                hits[name][ctype]["n"] += 1
                for k in KS:
                    hits[name][ctype][k] += target in ranks[:k]
            first[name][q["qid"]] = target in ranks[:1]

    print(f"검색 적중률 (금융 공통 {len(questions)}문항, 조각 {len(docs)}개)")
    print(f"{'':22}{'유형':<10}" + "".join(f"hit@{k:<8}" for k in KS))
    for name in runs:
        for ctype in ("전체", "paragraph", "table", "image"):
            c = hits[name][ctype]
            print(f"{name:<22}{ctype:<10}" + "".join(f"{c[k] / c['n']:>4.0%} ({c[k]:>2})  " for k in KS) + f"n={c['n']}")
    a, b = "v2 ko-sroberta+BM25", "v3 KURE-v1+BM25"
    print("\nhit@1이 달라진 문항 (v2 → v3)")
    for q in questions:
        if first[a][q["qid"]] != first[b][q["qid"]]:
            mark = "v3만 맞음" if first[b][q["qid"]] else "v2만 맞음"
            print(f"  {q['qid']} {q['context_type']:<9} {mark}  {q['question'][:50]}")


if __name__ == "__main__":
    main()
