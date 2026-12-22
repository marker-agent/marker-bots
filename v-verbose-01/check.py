"""교육 봇 동작 확인: 튜닝 시험지(교육 40)를 풀고 LLM 없는 지표만 잰다. (채점은 MARKER가)

- hit@12: 정답 (파일, 쪽)이 조각 12개 안에 있나 (함정은 정답 쪽이 없어서 뺌)
- 근거 맞음: 답에 단 근거 번호 중 정답 (파일, 쪽)이 있나
- 학교급 섞임: 정답이 기재요령(D02~D04)인데 답에 다른 학교급 기재요령을 근거로 달았나
- 답 길이 · 근거 개수 (평균): 수다쟁이인지
- 거절: 함정에서 모른다고 했나 / 함정이 아닌데 모른다고 했나
- 시간 · 토큰 · 비용 (gpt-4o-mini reduce만. map은 로컬이라 0원)

실행 (레포 맨 위에서, 유료 LLM을 문항당 1번 부름):
    python v-verbose-01/check.py --limit 5
    python v-verbose-01/check.py               # 40문항 전부
결과는 data/check/v-verbose-01-<시각>.jsonl (git 제외)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402

RECORDS = ("D02", "D03", "D04")  # 초 · 중 · 고 생활기록부 기재요령


def doc_of(file_name: str) -> str:
    m = re.search(r"D\d+", file_name or "")
    return m.group(0) if m else ""


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--genre", choices=tuple(config.GENRES), help="장르 (기본 GENRE 환경변수, 없으면 교육)")
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)  # bot을 불러오기 전에 (검색이 이 장르 조각만 봄)

    from bot import ask

    rows = [json.loads(line) for line in config.EXAM.open(encoding="utf-8")]
    if args.limit:
        rows = rows[: args.limit]
    out_path = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{datetime.now():%m%d-%H%M}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    stats = {"hit": [0, 0], "cite_ok": [0, 0], "mixed": [0, 0], "trap_refused": [0, 0], "normal_refused": [0, 0]}
    lengths, n_cites, secs, tok_in, tok_out = [], [], [], 0, 0
    with out_path.open("w", encoding="utf-8") as f:
        for i, q in enumerate(rows, start=1):
            t = time.time()
            r = ask(q["text"])
            sec = time.time() - t
            meta, refused = r["meta"], r["meta"]["refused"]
            u = meta.get("usage") or {}
            tok_in += u.get("input_tokens", 0)
            tok_out += u.get("output_tokens", 0)
            secs.append(sec)
            cited = [s for s in r["sources"] if s["cited"]]
            rec = {"id": q["id"], "kind": q["kind"], "question": q["text"], "gold": q["gold_answer"],
                   "gold_source": q["gold_source"], "gold_pages": q["gold_pages"], "answer": r["answer"],
                   "status": meta["status"], "refused": refused, "cites": meta["cites"],
                   "sources": [{k: s[k] for k in ("chunk_id", "source", "page", "score", "cited", "summary")} for s in r["sources"]],
                   "usage": u, "sec": round(sec, 1)}
            if q["kind"] == "함정" or not q["gold_source"]:
                stats["trap_refused"][0] += refused
                stats["trap_refused"][1] += 1
            else:
                gold = {(q["gold_source"], p) for p in q["gold_pages"]}
                rec["hit@12"] = any((s["source"], s["page"]) in gold for s in r["sources"])
                stats["hit"][0] += rec["hit@12"]
                stats["hit"][1] += 1
                stats["normal_refused"][0] += refused
                stats["normal_refused"][1] += 1
                if not refused:
                    rec["cite_ok"] = any((s["source"], s["page"]) in gold for s in cited)
                    stats["cite_ok"][0] += rec["cite_ok"]
                    stats["cite_ok"][1] += 1
                    lengths.append(len(r["answer"]))
                    n_cites.append(len(meta["cites"]))
                    g = doc_of(q["gold_source"])
                    if g in RECORDS:
                        rec["mixed"] = any(doc_of(s["source"]) in RECORDS and doc_of(s["source"]) != g for s in cited)
                        stats["mixed"][0] += rec["mixed"]
                        stats["mixed"][1] += 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"{i:2d} {q['kind']:5s} {meta['status']:9s} {len(r['answer']):4d}자 근거{len(meta['cites']):2d} "
                  f"{sec:4.0f}초 {r['answer'].splitlines()[0][:40]}", flush=True)

    cost = tok_in * config.PRICE_IN / 1e6 + tok_out * config.PRICE_OUT / 1e6
    names = {"hit": "hit@12 (함정 뺌)", "cite_ok": "근거 맞음", "mixed": "학교급 섞임",
             "trap_refused": "함정 거절", "normal_refused": "함정 아닌데 거절"}
    print("\n결과:", out_path)
    for k, (a, n) in stats.items():
        print(f"  {names[k]:15s} {a}/{n}" + (f" ({a / n:.0%})" if n else ""))
    avg = lambda xs: sum(xs) / len(xs) if xs else 0  # noqa: E731
    print(f"  답 길이 평균      {avg(lengths):.0f}자 · 근거 개수 평균 {avg(n_cites):.1f}개")
    print(f"  시간 평균         {avg(secs):.0f}초/문항")
    print(f"  토큰 (reduce)     입력 {tok_in} · 출력 {tok_out} → ${cost:.4f} (문항당 ${cost / max(len(rows), 1):.5f})")


if __name__ == "__main__":
    main()
