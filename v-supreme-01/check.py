"""모범생 봇 동작 확인: 튜닝 시험지(장르마다 40)를 풀고 LLM 없는 지표만 잰다. (제대로 된 자체 평가는 나중에)

- hit@5: 정답 (파일, 쪽)이 근거 5개 안에 있나 (함정은 정답 쪽이 없어서 뺌)
- 거절: 함정에서 모른다고 했나 / 함정이 아닌데 모른다고 했나
- 되묻기: 애매 문항에서 되물었나 (참고용, 애매 문항 정답은 조건을 붙인 답)
- 숫자 맞음: 정답에 있는 숫자가 답에 모두 있나 (쉼표 무시). 숫자 없는 정답은 뺌
- 예/아니요 맞음: 정답이 네/아니요로 시작하면 같은지 (틀린 전제 포함)

실행 (레포 맨 위에서, LLM을 문항당 2번 부름):
    python v-supreme-01/check.py --limit 5
    python v-supreme-01/check.py               # 40문항 전부 (LLM 80번)
    python v-supreme-01/check.py --genre commerce --limit 5
결과는 data/check/v-supreme-01-<장르>-<시각>.jsonl (git 제외)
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
    return {n.replace(",", "") for n in NUM.findall(text or "")}


def yesno_of(text: str) -> str | None:
    m = re.match(r"\s*(네|아니요|아니오)", text or "")
    return None if not m else ("네" if m.group(1) == "네" else "아니요")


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
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)  # bot을 불러오기 전에 (검색이 이 장르 조각만 봄)

    from bot import ask

    rows = [json.loads(line) for line in config.EXAM.open(encoding="utf-8")]
    if args.limit:
        rows = rows[: args.limit]
    out_path = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{datetime.now():%m%d-%H%M}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    stats = {"hit": [0, 0], "trap_refused": [0, 0], "normal_refused": [0, 0], "clarify": [0, 0],
             "num_ok": [0, 0], "yn_ok": [0, 0]}
    with out_path.open("w", encoding="utf-8") as f:
        for i, q in enumerate(rows, start=1):
            t = time.time()
            r = ask_retry(ask, q["text"])
            if r is None:
                f.write(json.dumps({"id": q["id"], "kind": q["kind"], "error": "Gemini 호출 실패"}, ensure_ascii=False) + "\n")
                print(f"{i:2d} {q['kind']:5s} 오류 (건너뜀)", flush=True)
                continue
            refused = r["meta"]["refused"]
            got = {(s["source"], s["page"]) for s in r["sources"]}
            rec = {"id": q["id"], "kind": q["kind"], "question": q["text"], "gold": q["gold_answer"],
                   "answer": r["answer"], "status": r["meta"]["status"], "query": r["meta"]["query"],
                   "refused": refused, "sec": round(time.time() - t, 1)}
            if q["kind"] == "함정":
                stats["trap_refused"][0] += refused
                stats["trap_refused"][1] += 1
            else:
                hit = any((q["gold_source"], p) in got for p in q["gold_pages"])
                stats["hit"][0] += hit
                stats["hit"][1] += 1
                stats["normal_refused"][0] += refused
                stats["normal_refused"][1] += 1
                if q["kind"] == "애매":
                    stats["clarify"][0] += r["meta"]["status"] == "clarify"
                    stats["clarify"][1] += 1
                rec["hit@5"] = hit
                if nums(q["gold_answer"]):
                    ok = nums(q["gold_answer"]) <= nums(r["answer"])
                    stats["num_ok"][0] += ok
                    stats["num_ok"][1] += 1
                    rec["num_ok"] = ok
                if yesno_of(q["gold_answer"]):
                    ok = yesno_of(q["gold_answer"]) == yesno_of(r["answer"])
                    stats["yn_ok"][0] += ok
                    stats["yn_ok"][1] += 1
                    rec["yn_ok"] = ok
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"{i:2d} {q['kind']:5s} {r['meta']['status']:9s} {r['answer'].splitlines()[0][:50]}", flush=True)
            time.sleep(8)  # 문항당 LLM 2번 → 분당 15회 한도 아래로

    print("\n결과:", out_path)
    names = {"hit": "hit@5 (함정 뺌)", "trap_refused": "함정 거절", "normal_refused": "함정 아닌데 거절", "clarify": "애매에서 되묻기",
             "num_ok": "숫자 맞음", "yn_ok": "예/아니요 맞음"}
    for k, (a, n) in stats.items():
        print(f"  {names[k]:15s} {a}/{n}" + (f" ({a / n:.0%})" if n else ""))


if __name__ == "__main__":
    main()
