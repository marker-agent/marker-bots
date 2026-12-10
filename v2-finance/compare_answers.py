"""collect_answers.py로 받은 답 파일들을 marker m0 규칙 채점기로 채점하고 나란히 비교한다.

실행 (레포 맨 위에서, marker 레포의 agent 폴더 경로를 넘김. marker는 읽기만 함):
    python v2-finance/compare_answers.py --marker ../marker/agent \\
        "v1(Gemma)=data/answers/v1-gemma-run1.jsonl,data/answers/v1-gemma-run2.jsonl" \\
        "v2(Gemma)=data/answers/v2-woong3e-run1.jsonl,data/answers/v2-woong3e-run2.jsonl"

이름=파일1[,파일2]. 파일이 둘이면 흔들림(같은 질문에 답 글자가 달라진 수)도 잰다. 채점은 첫 파일로.

보는 값
- 흔들림: 두 번 돌린 답의 글자가 하나라도 다른 문항 수 (m0 등급이 달라진 문항 수도 같이)
- 거절률: m0 is_refusal()이 "자료에 없다" 류로 본 답의 비율 (공통 30은 모두 답이 있는 질문이라 거절은 오답)
- 숫자 · 조항 점수: 정답에 핵심값(숫자 · 날짜 · 기관명, m0 extract_facts)이 있는 문항만 골라 m0 점수 평균
  (정답 1, 부분 0.5, 오답 0) · 핵심값 재현율(맞힌 핵심값 / 전체 핵심값)
- m0 점수 · 등급 · 판정 · 근거 쪽 적중(page_hit) · 찍어서 맞힘(not_in_bot_sources)
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

POINT = {"정답": 1.0, "부분": 0.5, "오답": 0.0}


def load(path: str) -> list[dict]:
    return [json.loads(line) for line in open(path, encoding="utf-8") if line.strip()]


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--marker", type=Path, required=True, help="marker 레포의 agent 폴더 (judge/rule.py가 있는 곳)")
    p.add_argument("--out", type=Path, help="문항별 판정을 jsonl로 저장")
    p.add_argument("runs", nargs="+", help="이름=답파일[,답파일2]")
    a = p.parse_args()
    sys.path.insert(0, str(a.marker))
    from judge.rule import clean_gold, extract_facts, fact_in, is_refusal, judge

    def has_key_facts(r: dict) -> bool:
        q = r["question"]
        q_facts = extract_facts(q)
        return any(not fact_in(f, q, q_facts) for f in extract_facts(clean_gold(r["gold_answer"])))

    table, rows_out = [], []
    for spec in a.runs:
        name, files = spec.split("=", 1)
        runs = [load(f) for f in files.split(",")]
        first = runs[0]
        res = {r["id"]: judge(r) for r in first}
        n = len(first)
        errors = sum("error" in r for r in first)
        refusals = sum(is_refusal(r.get("answer") or "") for r in first)
        fact_ids = [r["id"] for r in first if has_key_facts(r)]
        fact_total = sum(res[i]["checks"]["facts_total"] for i in fact_ids)
        fact_hit = sum(len(res[i]["checks"]["facts_matched"]) for i in fact_ids)
        row = {
            "봇": name, "n": n, "오류": errors,
            "m0 점수": round(sum(POINT[x["grade"]] for x in res.values()) / n, 3),
            "등급": dict(Counter(x["grade"] for x in res.values())),
            "판정": dict(Counter(x["verdict"] for x in res.values())),
            "거절률": f"{refusals / n:.0%} ({refusals}/{n})",
            "숫자·조항 문항": len(fact_ids),
            "숫자·조항 m0 점수": round(sum(POINT[res[i]["grade"]] for i in fact_ids) / len(fact_ids), 3),
            "숫자·조항 핵심값 재현율": f"{fact_hit / fact_total:.0%} ({fact_hit}/{fact_total})",
            "근거 쪽 적중": sum(bool(x["checks"]["page_hit"]) for x in res.values()),
            "찍어서 맞힘": sum("not_in_bot_sources" in x["flags"] for x in res.values()),
        }
        if len(runs) > 1:
            second = {r["id"]: r for r in runs[1]}
            changed = [r["id"] for r in first if (r.get("answer") or "") != (second[r["id"]].get("answer") or "")]
            grade_changed = [i for i in changed if judge(second[i])["grade"] != res[i]["grade"]]
            row["흔들림(답 글자)"] = f"{len(changed)}/{n}"
            row["흔들림(m0 등급)"] = f"{len(grade_changed)}/{n}"
            row["흔들린 문항"] = changed
        table.append(row)
        for r in first:
            rows_out.append({"봇": name, "id": r["id"], "context_type": r.get("context_type"), "grade": res[r["id"]]["grade"],
                             "verdict": res[r["id"]]["verdict"], "refusal": is_refusal(r.get("answer") or ""),
                             "page_hit": res[r["id"]]["checks"]["page_hit"], "reason": res[r["id"]]["reason"]})

    for row in table:
        print(json.dumps(row, ensure_ascii=False))
    if a.out:
        a.out.parent.mkdir(parents=True, exist_ok=True)
        a.out.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows_out), encoding="utf-8")


if __name__ == "__main__":
    main()
