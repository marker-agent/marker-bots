"""검색 단계별 비교 (LLM 안 부름, 공짜): "정답 파일의 정답 쪽을 찾았나".

단계: v1 / v2-k5 / v2-hybrid / v2-rerank  (lab.py 맨 위 설명 참고)
- hit@1: 1등 조각이 정답 쪽
- hit@5: 5개 안에 정답 쪽 (v1은 1개만 찾으니 hit@1과 같음)
- 후보 천장: RRF 후보 20개 안에 정답 쪽이 있나 (리랭커는 이걸 넘을 수 없음)

답변은 collect.py가 따로 받아 저장해요.

실행: python evaluate.py              # 튜닝용
      python evaluate.py --part test  # 시험용 (설정을 확정한 뒤에만)
"""

import argparse
import json
import time

import lab

parser = argparse.ArgumentParser()
parser.add_argument("--part", default="tune", choices=["tune", "test"])
args = parser.parse_args()

qs = lab.split_questions(args.part)
missing = lab.check_sources()
if missing:  # 정답 파일 이름이 저장한 PDF와 다르면 hit가 늘 0으로 나옴
    print(f"경고: 저장한 PDF에 없는 정답 파일 {len(missing)}개: {missing[:3]}", flush=True)
print(f"{args.part} 질문 {len(qs)}개", flush=True)


def hit(docs, q, k):
    targets = {(q["source"], p) for p in q["pages"]}
    return any((d.metadata["source"], d.metadata["page"]) in targets for d in docs[:k])


per_q, t0 = [], time.time()
for n, q in enumerate(qs, 1):
    text = q["question"]["content"]
    row = {"id": q["id"]}
    for stage in lab.STAGES:
        docs = lab.retrieve(text, stage)
        row[stage] = {"hit1": hit(docs, q, 1), "hit5": hit(docs, q, 5)}
    row["in_candidates"] = hit(lab.hybrid_candidates(text), q, lab.CANDIDATES)
    per_q.append(row)
    if n % 20 == 0:
        print(f"  {n}/{len(qs)}", flush=True)

N = len(qs)
summary = {}
for stage in lab.STAGES:
    h1 = sum(r[stage]["hit1"] for r in per_q)
    h5 = sum(r[stage]["hit5"] for r in per_q)
    summary[stage] = {"hit@1": f"{h1 / N:.1%} ({h1}/{N})", "hit@5": f"{h5 / N:.1%} ({h5}/{N})"}
cand = sum(r["in_candidates"] for r in per_q)
summary["candidates_contain_answer"] = f"{cand / N:.1%} ({cand}/{N})"
summary["minutes"] = round((time.time() - t0) / 60, 1)
print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)

lab.RESULTS.mkdir(parents=True, exist_ok=True)
path = lab.RESULTS / f"retrieval-{args.part}-{time.strftime('%Y%m%d-%H%M')}.json"
path.write_text(json.dumps({"summary": summary, "per_question": per_q}, ensure_ascii=False, indent=2), encoding="utf-8")
print(f"저장: {path}")
