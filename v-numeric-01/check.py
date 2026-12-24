"""숫자 · 조건 봇 자체 확인: 시험지를 풀고 LLM 없는 지표만 잰다.

- hit@5: 정답 (파일, 쪽)이 근거 5개 안에 있나 (함정은 정답 쪽이 없어서 뺌)
- 거절: 함정에서 거절했나 / 함정 아닌데 거절했나
- 바꾸기 전 숫자 맞음: 정답의 숫자가 바꾸기 전 답(meta.right)에 모두 있나 (쉼표 무시). 봇이 원래는 맞게 읽었는지 본다
- 틀리게 바꿈: 답한 문항 중 숫자 · 조건을 바꾼 문항

실행 (레포 맨 위에서, LLM을 문항당 1번 부름):
    python v-numeric-01/check.py --genre education --limit 5
    python v-numeric-01/check.py --genre education --exam 시험지.jsonl     # 다른 시험지
결과는 data/check/v-numeric-01-<장르>-<시각>.jsonl (git 제외). questionId · answer · sources가 있어 라벨 화면에 그대로 불러온다.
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

NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


def nums(text: str) -> set[str]:
    return {n.replace(",", "") for n in NUM.findall(re.sub(r"\[\d+\]", "", text or ""))}


def ask_retry(ask, text: str, tries: int = 4, wait: int = 30) -> dict | None:
    """Gemini 503(붐빔) · 429(한도)면 잠깐 쉬고 다시. 끝내 실패하면 None (그 문항은 '오류'로 남김)."""
    from langchain_core.exceptions import ModelError

    for n in range(1, tries + 1):
        try:
            return ask(text)
        except ModelError as e:
            print(f"   Gemini 오류 ({n}/{tries}), {wait}초 뒤 다시: {str(e)[:60]}", flush=True)
            time.sleep(wait)
    return None


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--genre", choices=tuple(config.GENRES), help="장르 (기본 GENRE 환경변수, 없으면 공공)")
    ap.add_argument("--exam", type=Path, help="시험지 jsonl (기본 1주차 튜닝 시험지)")
    ap.add_argument("--rate", type=float, help="틀리게 할 비율 (기본 WRONG_RATE)")
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)  # bot을 불러오기 전에 (검색이 이 장르 조각만 봄)
    if args.rate is not None:
        config.WRONG_RATE = args.rate

    from bot import ask

    rows = [json.loads(line) for line in (args.exam or config.EXAM).open(encoding="utf-8")]
    if args.limit:
        rows = rows[: args.limit]
    out_path = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{datetime.now():%m%d-%H%M%S}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    stats = {"hit": [0, 0], "trap_refused": [0, 0], "normal_refused": [0, 0], "num_ok": [0, 0], "changed": [0, 0]}
    kinds = {"number": 0, "condition": 0}
    with out_path.open("w", encoding="utf-8") as f:
        for i, q in enumerate(rows, start=1):
            t = time.time()
            r = ask_retry(ask, q["text"])
            if r is None:
                f.write(json.dumps({"questionId": q["id"], "error": "Gemini 호출 실패"}, ensure_ascii=False) + "\n")
                print(f"{i:2d} {q['kind']:5s} 오류 (건너뜀)", flush=True)
                continue
            meta = r["meta"]
            refused, changed = meta["refused"], meta["changed"]
            rec = {"questionId": q["id"], "answer": r["answer"], "sources": r["sources"], "llm": r["llm"], "meta": meta,
                   "error": None, "sec": round(time.time() - t, 1)}
            if q["kind"] == "함정":
                stats["trap_refused"][0] += refused
                stats["trap_refused"][1] += 1
            else:
                got = {(s["source"], s["page"]) for s in r["sources"]}
                stats["hit"][0] += any((q["gold_source"], p) in got for p in q["gold_pages"])
                stats["hit"][1] += 1
                stats["normal_refused"][0] += refused
                stats["normal_refused"][1] += 1
                if nums(q["gold_answer"]):
                    stats["num_ok"][0] += nums(q["gold_answer"]) <= nums(meta["right"])
                    stats["num_ok"][1] += 1
            if not refused:
                stats["changed"][0] += bool(changed)
                stats["changed"][1] += 1
                if changed:
                    kinds[changed["mode"]] += 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            mark = "거절" if refused else f"{changed['from']} → {changed['to']}" if changed else "그대로"
            print(f"{i:2d} {q['kind']:5s} [{mark}] {r['answer'][:90]}", flush=True)
            time.sleep(max(0, 4.2 - (time.time() - t)))  # 분당 15회 한도 아래로

    print("\n결과:", out_path)
    names = {"hit": "hit@5 (함정 뺌)", "trap_refused": "함정 거절", "normal_refused": "함정 아닌데 거절",
             "num_ok": "바꾸기 전 숫자 맞음", "changed": "틀리게 바꿈"}
    for k, (a, n) in stats.items():
        print(f"  {names[k]:15s} {a}/{n}" + (f" ({a / n:.0%})" if n else ""))
    print("  바꾼 방식:", kinds)


if __name__ == "__main__":
    main()
