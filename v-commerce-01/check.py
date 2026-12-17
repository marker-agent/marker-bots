"""색인 확인: 튜닝 시험지 커머스 40문항으로 벡터 검색만 hit@k를 잰다 (LLM 안 부름).

정답 쪽은 (gold_source, gold_pages)로 맞춰 본다 (봇마다 다른 chunk_id 말고).

실행 (레포 맨 위에서, ingest.py를 먼저):
    python v-commerce-01/check.py
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402

KS = (1, 3, 5, 10)


def main() -> None:
    from retrieval import PgStore

    store = PgStore()
    print(f"DB 조각 {store.count()}개 (bot={config.BOT_NAME}, chunk_version={config.CHUNK_VERSION})")
    qs = [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()]
    qs = [q for q in qs if q.get("gold_source") and q.get("gold_pages")]
    hits = {k: 0 for k in KS}
    by_doc: dict[str, list[int]] = {}
    by_table = 0  # 위 5개 중 정답 쪽 조각이 표 조각인 문항
    for q in qs:
        gold = {(q["gold_source"], p) for p in q["gold_pages"]}
        rows = store.similar(q["text"], max(KS))
        got = [(s, p) for _, s, p, _ in rows]
        for k in KS:
            hits[k] += any(x in gold for x in got[:k])
        by_doc.setdefault(q["gold_source"][:7], []).append(any(x in gold for x in got[:5]))
        by_table += any((s, p) in gold and t == "표" for _, s, p, t in rows[:5])
    print(f"정답 쪽 있는 문항 {len(qs)}개: " + " · ".join(f"hit@{k} {hits[k] / len(qs):.0%}" for k in KS))
    print(f"위 5개 안에서 정답 쪽을 표 조각으로 맞힌 문항 {by_table}개")
    print("문서별 hit@5: " + " · ".join(f"{d} {sum(v)}/{len(v)}" for d, v in sorted(by_doc.items())))


if __name__ == "__main__":
    main()
