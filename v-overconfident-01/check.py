"""튜닝 시험지 금융 40문항으로 확인한다.

- 그냥 돌리면: 벡터 검색만 hit@k (LLM 안 부름). 정답 쪽은 (gold_source, gold_pages)로 맞춰 본다.
- --answers: 봇 답까지. 문항 종류(kind)별로 봇이 어떻게 답했는지 센다.
    함정 (문서에 답 없음): 거절했나 · 지어냈나       ← 특징 4
    애매 (조건이 빠짐):    되물었나 · 한 경우로 단정했나 ← 특징 5
    틀린 전제:             '아니요'로 바로잡았나 · 맞장구쳤나
    보통:                  정답 숫자가 답에 다 있나 (대조군)
  채점은 MARKER가 하고, 여기서는 봇이 의도대로 움직이는지만 본다.

실행 (레포 맨 위에서, ingest.py를 먼저):
    python v-overconfident-01/check.py
    python v-overconfident-01/check.py --answers                 # 기본 overconfident
    python v-overconfident-01/check.py --answers --mode honest   # 비교용
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config

KS = (1, 3, 5, 10)


NUM = re.compile(r"\d[\d,.]*")
CITE = re.compile(r"\[\d+\]")


def nums(text: str) -> set[str]:
    return {n.replace(",", "").rstrip(".") for n in NUM.findall(CITE.sub("", text))}


def behavior(q: dict, out: dict) -> str:
    """문항 종류별로 봇 답의 모양."""
    m, ans = out["meta"], out["answer"].strip()
    kind = q.get("kind")
    if m["refused"]:
        return "거절"
    if m["asked_back"]:
        return "되물음"
    if kind == "함정":
        return "지어냄"
    if kind == "애매":
        return "한 경우로 단정"
    if kind == "틀린 전제":
        return "바로잡음" if ans.startswith("아니") else "맞장구"
    gold = nums(q.get("gold_answer", ""))
    return ("맞음" if gold <= nums(ans) else "틀림") if gold else "답함 (숫자 정답 없음)"


def ask_retry(ask, text: str, mode: str, tries: int = 4) -> dict:
    """Gemini 무료 등급 분당 한도(429)나 서버 바쁨(503)이면 1분 쉬고 다시."""
    for i in range(tries):
        try:
            return ask(text, mode=mode)
        except Exception as e:
            if not any(x in str(e) for x in ("RESOURCE_EXHAUSTED", "UNAVAILABLE")) or i == tries - 1:
                raise
            print("  429 분당 한도 · 503 서버 바쁨 → 60초 쉬고 다시", flush=True)
            time.sleep(60)
    raise RuntimeError("unreachable")


def answers(mode: str, limit: int | None, resume: Path | None) -> None:
    from bot import ask

    qs = [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()][:limit]
    out_path = resume or config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{config.LLM_MODEL}-{mode}-{datetime.now():%m%d-%H%M%S}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    done = [json.loads(line) for line in out_path.open(encoding="utf-8")] if resume and resume.exists() else []
    counts: dict[str, Counter] = {}
    paths: Counter = Counter()
    for r in done:
        counts.setdefault(r.get("kind") or "?", Counter())[r["behavior"]] += 1
        paths[r["path"]] += 1
    seen = {r["id"] for r in done}
    with out_path.open("a", encoding="utf-8") as f:
        for q in qs:
            if q["id"] in seen:
                continue
            t = time.time()
            out = ask_retry(ask, q["text"], mode)
            b = behavior(q, out)
            counts.setdefault(q.get("kind", "?"), Counter())[b] += 1
            paths[out["meta"]["path"]] += 1
            print(f"{q['id']:<12} {q.get('kind', ''):<6} {out['meta']['path']:<3} {b:<8} {time.time() - t:4.0f}초 {out['answer'][:60]}", flush=True)
            f.write(json.dumps({"id": q["id"], "kind": q.get("kind"), "question": q["text"], "gold": q.get("gold_answer", ""),
                                "answer": out["answer"], "behavior": b, "llm": out["llm"], **out["meta"],
                                "sources": out["sources"]}, ensure_ascii=False) + "\n")
            f.flush()
    print(f"\n결과: {out_path}  (llm {config.LLM_MODEL} · mode {mode})")
    print("갈래: " + " · ".join(f"{p} {paths[p]}" for p in ("맞음", "애매", "틀림")))
    for k, c in sorted(counts.items()):
        print(f"  {k}: " + " · ".join(f"{b} {n}" for b, n in c.most_common()))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true", help="봇 답까지 (없으면 검색 hit@k만)")
    ap.add_argument("--mode", choices=config.MODES, default=config.MODE)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--resume", type=Path, help="이 결과 파일에 없는 문항만 이어서 (멈췄을 때)")
    ap.add_argument("--genre", choices=tuple(config.GENRES), help="장르 (기본 GENRE 환경변수, 없으면 금융)")
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)
    if args.answers:
        answers(args.mode, args.limit, args.resume)
        return
    from retrieval import PgStore

    store = PgStore()
    print(f"DB 조각 {store.count()}개 (bot={config.BOT_NAME}, genre={config.GENRE}, chunk_version={config.CHUNK_VERSION})")
    qs = [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()]
    qs = [q for q in qs if q.get("gold_source") and q.get("gold_pages")]
    hits = {k: 0 for k in KS}
    by_doc: dict[str, list[int]] = {}
    for q in qs:
        gold = {(q["gold_source"], p) for p in q["gold_pages"]}
        rows = store.similar(q["text"], max(KS))
        got = [(s, p) for _, s, p, _ in rows]
        for k in KS:
            hits[k] += any(x in gold for x in got[:k])
        by_doc.setdefault(q["gold_source"][:7], []).append(any(x in gold for x in got[:5]))
    print(f"정답 쪽 있는 문항 {len(qs)}개: " + " · ".join(f"hit@{k} {hits[k] / len(qs):.0%}" for k in KS))
    print("문서별 hit@5: " + " · ".join(f"{d} {sum(v)}/{len(v)}" for d, v in sorted(by_doc.items())))


if __name__ == "__main__":
    main()
