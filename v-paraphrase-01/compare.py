"""두 모드(paraphrase · verbatim) 결과 파일을 나란히 비교한다.

- 문항 종류 · 답의 종류(answer_type)별로 모드마다 봇 답 모양을 센다 (지금 check.py 규칙으로 다시 매김).
- 헛경보 비교에 쓸 문항 = 두 모드가 다 '맞음'인 문항. 그 문항들의 글자 그대로 비율을 모드별로 본다.
- 두 모드 다 맞은 문항 id는 --out 파일로 써 둔다 (MARKER 채점 후 헛경보율을 이 문항들로만 셈).

실행 (레포 맨 위에서):
    python v-paraphrase-01/compare.py data/check/<paraphrase 결과>.jsonl data/check/<verbatim 결과>.jsonl
    python v-paraphrase-01/compare.py --genre education <교육 paraphrase>.jsonl <교육 verbatim>.jsonl
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from common import genre as genres  # noqa: E402
from check import answer_type, behavior, questions  # noqa: E402

ORDER = ("그대로 옮김", "계산", "여러 쪽 결합", "함정", "애매", "틀린 전제")


def score(q: dict, row: dict) -> str:
    """check.py 규칙으로 다시 매기고, 숫자 정답 없는 문항은 judge.py 판정을 씀."""
    b = behavior(q, {"answer": row["answer"], "meta": row})
    if b == "답함 (숫자 정답 없음)" and "judge" in row:
        return row["judge"]["verdict"]
    return b


def load(path: Path) -> dict[str, dict]:
    return {r["id"]: r for r in map(json.loads, path.open(encoding="utf-8"))}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("paraphrase", type=Path)
    ap.add_argument("verbatim", type=Path)
    ap.add_argument("--out", type=Path, help="두 모드 다 맞은 문항 id 목록 (jsonl)")
    genres.add_arg(ap)
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)
    qs = {q["id"]: q for q in questions(None)}
    runs = {"paraphrase": load(args.paraphrase), "verbatim": load(args.verbatim)}
    extra = sorted({i for rs in runs.values() for i in rs} - set(qs))
    if extra:
        raise SystemExit(f"{config.GENRE} 시험지에 없는 문항 {len(extra)}개: {extra[:3]} … (--genre를 결과 장르와 맞춰 주세요)")
    beh = {m: {i: score(qs[i], r) for i, r in rs.items() if i in qs} for m, rs in runs.items()}
    llm = next(iter(runs["paraphrase"].values()))["llm"]
    print(f"LLM {llm} · 문항 {len(qs)}개 (paraphrase {len(runs['paraphrase'])} · verbatim {len(runs['verbatim'])})\n")

    by_type: dict[str, list[str]] = {}
    for i, q in qs.items():
        by_type.setdefault(answer_type(q), []).append(i)
    print("| 답의 종류 | 문항 | paraphrase | verbatim |\n| --- | --- | --- | --- |")
    for t in ORDER:
        ids = by_type.get(t, [])
        cells = [" · ".join(f"{b} {n}" for b, n in Counter(beh[m].get(i, "없음") for i in ids).most_common()) for m in runs]
        print(f"| {t} | {len(ids)} | {cells[0]} | {cells[1]} |")

    both = [i for i in qs if beh["paraphrase"].get(i) == "맞음" and beh["verbatim"].get(i) == "맞음"]
    print(f"\n두 모드 다 '맞음' (헛경보 비교에 씀): {len(both)}문항 — "
          + " · ".join(f"{t} {sum(answer_type(qs[i]) == t for i in both)}" for t in ORDER[:3]))
    for m, rs in runs.items():
        v = [rs[i]["verbatim"] for i in both]
        steps = [r["steps"] for r in rs.values()]
        print(f"  {m:<10} 글자 그대로 평균 {sum(v) / max(len(v), 1):.0%} · 답 길이 평균 "
              f"{sum(len(rs[i]['answer']) for i in both) / max(len(both), 1):.0f}자 · 평균 {sum(steps) / len(steps):.1f}단계")
    if args.out:
        with args.out.open("w", encoding="utf-8") as f:
            for i in both:
                f.write(json.dumps({"id": i, "answer_type": answer_type(qs[i]), "llm": llm}, ensure_ascii=False) + "\n")
        print(f"\n두 모드 다 맞은 문항: {args.out}")


if __name__ == "__main__":
    main()
