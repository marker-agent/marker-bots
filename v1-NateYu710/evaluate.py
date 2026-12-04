"""공통 평가 질문 30개로 v1-NateYu710 돌려 보기.

질문마다 봇 답 · 찾은 조각(본문 포함) · 근거 쪽 맞음(hit@1) · 정답 쪽 순위(상위 5개 안)를 저장한다.
답이 맞는지(⭕/🔺/❌)와 지어냈는지는 사람이 결과 파일을 보고 판정한다.

    python v1-NateYu710/evaluate.py --limit 10        # 오늘은 10개만 (무료 하루 한도 때문)
    python v1-NateYu710/evaluate.py                   # 남은 것 이어서 (이미 한 qid는 건너뜀)
    python v1-NateYu710/evaluate.py --summary         # 봇은 안 부르고 저장된 결과로 점수만

결과: data/results/v1-NateYu710.jsonl (data/는 git 제외라 커밋되지 않음)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

from bot import K, MODEL, RETRYABLE_ERRORS, run  # noqa: E402
from rag_common import DATA_DIR, load_store  # noqa: E402

QUESTIONS = DATA_DIR / "questions_finance.jsonl"
OUT = DATA_DIR.parent.parent / "results" / "v1-NateYu710.jsonl"
DIAG_K = 5  # 진단용: 봇은 k=1 그대로, 검색만 따로 상위 5개를 본다


def load_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def target_rank(store, question: str, target: tuple[str, int]) -> int | None:
    """정답 파일·쪽 조각이 검색 상위 DIAG_K개 중 몇 등인지 (없으면 None)."""
    found = store.similarity_search(question, k=DIAG_K)
    for i, d in enumerate(found, 1):
        if (d.metadata["source"], d.metadata["page"]) == target:
            return i
    return None


def summarize(rows: list[dict]) -> None:
    groups: dict[str, list[dict]] = defaultdict(list)
    for r in rows:
        groups["전체"].append(r)
        groups[r["context_type"]].append(r)
    print(f"\n결과 {len(rows)}개 ({OUT})")
    for name, rs in groups.items():
        n = len(rs)
        # hit@1은 봇이 실제로 쓴 조각(hit1)으로 센다. hit@3·5는 검색만 따로 돌린 진단용(rank).
        cells = [f"hit@1 {sum(r['hit1'] for r in rs) / n:.0%}"]
        cells += [f"(진단) hit@{k} {sum(1 for r in rs if r['rank'] and r['rank'] <= k) / n:.0%}" for k in (3, 5)]
        print(f"  {name:<10} " + "  ".join(cells) + f"  (질문 {n}개)")
    print("\n답 판정(⭕/🔺/❌)과 충실성은 결과 파일의 answer · target_answer · context를 보고 직접 채점하세요.")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=None, help="이번에 새로 돌릴 질문 수")
    ap.add_argument("--summary", action="store_true", help="봇을 부르지 않고 저장된 결과로 점수만")
    args = ap.parse_args()

    done = load_jsonl(OUT)
    if args.summary:
        summarize(done)
        return

    done_ids = {r["qid"] for r in done}
    todo = [q for q in load_jsonl(QUESTIONS) if q["qid"] not in done_ids]
    if args.limit is not None:
        todo = todo[: args.limit]
    print(f"모델 {MODEL}, k={K} · 새로 돌릴 질문 {len(todo)}개 (이미 {len(done_ids)}개 끝남)")

    store = load_store()
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("a", encoding="utf-8") as f:
        for q in todo:
            target = (q["target_file_name"], int(q["target_page_no"]))
            try:
                answer, docs = run(q["question"])
            except RETRYABLE_ERRORS as e:  # 한도·붐빔이면 여기서 멈추고 다음에 이어서. 그 밖의 오류(코드 버그 등)는 그대로 터지게
                print(f"  {q['qid']} 실패, 여기서 멈춤 (다음에 이어서): {type(e).__name__}: {str(e)[:120]}")
                break
            top = docs[0].metadata if docs else {}
            row = {
                "qid": q["qid"],
                "context_type": q["context_type"],
                "question": q["question"],
                "target_answer": q["target_answer"],
                "target": {"source": target[0], "page": target[1]},
                "answer": answer,
                "sources": [{k: d.metadata.get(k) for k in ("chunk_id", "source", "page")} for d in docs],
                "context": "\n\n".join(d.page_content for d in docs),
                "hit1": (top.get("source"), top.get("page")) == target,
                "rank": target_rank(store, q["question"], target),
                "model": MODEL,
                "judge": None,  # 사람이 ⭕ / 🔺 / ❌
                "faithful": None,  # 사람이 ✅ / ⚠️ / ❌ (답이 context 안에서만 나왔나)
            }
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
            print(f"  {q['qid']} {'✅' if row['hit1'] else '❌'} 쪽  {answer[:60]!r}")

    summarize(load_jsonl(OUT))


if __name__ == "__main__":
    main()
