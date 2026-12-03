"""공통 30문항으로 v1 확인: 근거 쪽 hit@k · 응답 시간 · 토큰.

    python v1-who307/check.py --no-llm     # 검색만 (Gemini 안 부름, 키 없어도 됨)
    python v1-who307/check.py --limit 5    # Gemini까지 5문항만 (무료 한도 아끼기)
    python v1-who307/check.py              # 30문항 전부

정답 판정: 찾은 조각의 source == target_file_name 이고 page == target_page_no.
결과는 data/v1-who307/ 에 저장 (git 제외).
"""

from __future__ import annotations

import argparse
import json
import statistics
import sys
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "data" / "allganize" / "finance" / "questions_finance.jsonl"
OUT = ROOT / "data" / "v1-who307"
KS = (1, 3, 5)


def hit_rank(docs, q: dict) -> int | None:
    for i, d in enumerate(docs, 1):
        if d.metadata.get("source") == q["target_file_name"] and str(d.metadata.get("page")) == str(q["target_page_no"]):
            return i
    return None


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    ap = argparse.ArgumentParser()
    ap.add_argument("--no-llm", action="store_true", help="검색 hit@k만 재고 Gemini는 부르지 않음")
    ap.add_argument("--limit", type=int, default=None, help="Gemini에 보낼 문항 수 (앞에서부터)")
    args = ap.parse_args()

    qs = [json.loads(line) for line in QUESTIONS.read_text(encoding="utf-8").splitlines() if line.strip()]

    if args.no_llm:   # Gemini 없이 검색만: bot.py를 불러오지 않는다
        sys.path.insert(0, str(ROOT / "common"))
        from rag_common import load_store
        retriever = load_store().as_retriever(search_kwargs={"k": max(KS)})
    else:
        import bot
        retriever = bot.retriever.vectorstore.as_retriever(search_kwargs={"k": max(KS)})   # 같은 Chroma 재사용

    rows = []
    try:
        for i, q in enumerate(qs):
            row = {"qid": q["qid"], "type": q["context_type"], "rank": hit_rank(retriever.invoke(q["question"]), q)}
            rows.append(row)
            if args.no_llm or (args.limit is not None and i >= args.limit):
                continue
            try:
                r = bot.ask(q["question"], with_usage=True)
            except Exception as e:   # 429 하루 한도 · 503 붐빔 등: 그 줄에 적고 다음 문항으로
                row["error"] = f"{type(e).__name__}: {str(e)[:200]}"
                print(f"{q['qid']} 오류: {row['error']}")
                continue
            u = r["usage"] or {}
            row |= {"answer": r["answer"], "sources": r["sources"], "sec": r["sec"],
                    "in_tok": u.get("input_tokens"), "out_tok": u.get("output_tokens")}
            print(f"{q['qid']} {r['sec']:.1f}s in {row['in_tok']} out {row['out_tok']}")
    finally:   # Ctrl+C나 예상 못 한 오류로 멈춰도 받은 데까지는 저장
        if rows:
            save(rows, len(qs))


def save(rows: list[dict], total: int) -> None:
    def hits(rs):
        return {f"hit@{k}": round(sum(r["rank"] is not None and r["rank"] <= k for r in rs) / len(rs), 3) for k in KS}

    summary = {"all": {"n": len(rows)} | hits(rows)}
    if len(rows) < total:
        summary["stopped_early"] = f"{len(rows)}/{total}문항에서 멈춤"
    errors = [r["qid"] for r in rows if "error" in r]
    if errors:
        summary["llm_errors"] = errors
    for t in sorted({r["type"] for r in rows}):
        rs = [r for r in rows if r["type"] == t]
        summary[t] = {"n": len(rs)} | hits(rs)
    timed = [r for r in rows if "sec" in r]
    if timed:
        summary["llm"] = {
            "n": len(timed),
            "sec_median": statistics.median(r["sec"] for r in timed),
            "sec_max": max(r["sec"] for r in timed),
            "in_tok_avg": round(statistics.mean(r["in_tok"] or 0 for r in timed)),
            "out_tok_avg": round(statistics.mean(r["out_tok"] or 0 for r in timed)),
        }

    print("\n| 종류 | n | " + " | ".join(f"hit@{k}" for k in KS) + " |")
    print("| --- | --- | " + " | ".join("---" for _ in KS) + " |")
    for name, s in summary.items():
        if isinstance(s, dict) and "n" in s and name != "llm":
            print(f"| {name} | {s['n']} | " + " | ".join(f"{s[f'hit@{k}']:.0%}" for k in KS) + " |")
    if "llm" in summary:
        print("\nGemini:", summary["llm"])
    for key in ("stopped_early", "llm_errors"):
        if key in summary:
            print(f"{key}: {summary[key]}")

    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / f"check-{datetime.now():%Y%m%d-%H%M}.json"
    path.write_text(json.dumps({"summary": summary, "rows": rows}, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"\n저장: {path}")


if __name__ == "__main__":
    main()
