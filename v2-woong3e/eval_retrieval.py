"""v1(벡터만)과 v2(벡터 + Kiwi BM25, RRF) 검색 적중률을 금융 공통 30으로 나란히 잰다.

실행 (레포 맨 위에서):
    python v2-woong3e/eval_retrieval.py

hit@k: 위에서 k개 안에 정답 파일의 정답 쪽 조각이 하나라도 있으면 맞음 (common/ingest.py --check와 같은 기준).
v1 · v2 모두 LLM에는 조각 1개만 넘기니 hit@1이 실제 봇 검색 점수예요.
"""

from __future__ import annotations

import json
import sys
from collections import Counter, defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from retrieval import HybridSearch  # noqa: E402
from rag_common import DATA_DIR  # noqa: E402  (retrieval이 common을 경로에 넣어 둠)

KS = (1, 3, 5)


def main() -> None:
    questions = [json.loads(line) for line in open(DATA_DIR / "questions_finance.jsonl", encoding="utf-8")]
    hs = HybridSearch()
    runs = {
        "v1 벡터": lambda q: [hs.docs[i] for i in hs.vector_ids(q, max(KS))],
        "v2 벡터+BM25": lambda q: hs.search(q, k=max(KS)),
    }
    hits = {name: defaultdict(Counter) for name in runs}  # name → 유형 → k별 맞은 수
    first = {}  # name → qid → 맞았나(hit@1)
    for name, run in runs.items():
        first[name] = {}
        for q in questions:
            target = (q["target_file_name"], int(q["target_page_no"]))
            ranks = [(d.metadata["source"], d.metadata["page"]) for d in run(q["question"])]
            for ctype in ("전체", q["context_type"]):
                hits[name][ctype]["n"] += 1
                for k in KS:
                    hits[name][ctype][k] += target in ranks[:k]
            first[name][q["qid"]] = target in ranks[:1]

    print(f"검색 적중률 (금융 공통 {len(questions)}문항, 조각 {len(hs.ids)}개)")
    print(f"{'':16}{'유형':<10}" + "".join(f"hit@{k:<8}" for k in KS))
    for name in runs:
        for ctype in ("전체", "paragraph", "table", "image"):
            c = hits[name][ctype]
            print(f"{name:<16}{ctype:<10}" + "".join(f"{c[k] / c['n']:>4.0%} ({c[k]:>2})  " for k in KS) + f"n={c['n']}")
    a, b = runs
    print("\nhit@1이 달라진 문항")
    for q in questions:
        if first[a][q["qid"]] != first[b][q["qid"]]:
            mark = "v2만 맞음" if first[b][q["qid"]] else "v1만 맞음"
            print(f"  {q['qid']} {q['context_type']:<9} {mark}  {q['question'][:50]}")


if __name__ == "__main__":
    main()
