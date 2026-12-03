"""튜닝용 질문에 v1 · v2 답변을 한 번씩 받아 저장한다 (채점은 안 함).

왜 저장하나: Gemini(flash-lite)는 temperature를 무시해서 같은 질문에도 답이 매번 달라요.
MARKER 버전(m0, m1, m1+Jev …)끼리 비교할 때는 이 파일의 답을 그대로 넣어야 공정해요.

- 저장: data/korag-results/answers-tune.jsonl (한 줄 = 질문 하나 × 버전 하나)
- 끊겨도 다시 실행하면 이미 받은 줄은 건너뛰고 이어서 받음
- 검색(리랭커 포함)은 한 번만 하고, 429 · 503 같은 일시 오류는 답 만들기만 3번까지 다시 시도.
  그래도 안 되면 error로 기록
  (다시 실행하면 error 줄은 새로 받아 뒤에 붙음. 읽을 때는 error 없는 줄만 쓰면 됨)

실행: python collect.py              # 튜닝용 82개 × v1, v2
      python collect.py --part test  # 시험용 (설정을 확정한 뒤에만)
"""

import argparse
import json
import time
from datetime import datetime

import lab

parser = argparse.ArgumentParser()
parser.add_argument("--part", default="tune", choices=["tune", "test"])
parser.add_argument("--versions", default="v1,v2")
args = parser.parse_args()
TRIES = 3  # 답 만들기 시도 횟수 (lab.llm()의 max_retries=1과 곱해서 최대 Gemini 6번)

versions = args.versions.split(",")
qs = lab.split_questions(args.part)
lab.RESULTS.mkdir(parents=True, exist_ok=True)
out = lab.RESULTS / f"answers-{args.part}.jsonl"

done = set()
if out.exists():
    for line in open(out, encoding="utf-8"):
        r = json.loads(line)
        if "error" not in r:
            done.add((r["id"], r["version"]))

todo = [(q, v) for q in qs for v in versions if (q["id"], v) not in done]
print(f"{args.part} 질문 {len(qs)}개 × {versions} → 남은 {len(todo)}개", flush=True)

with open(out, "a", encoding="utf-8") as fp:
    for n, (q, v) in enumerate(todo, 1):
        row = {
            "id": q["id"], "version": v, "question": q["question"]["content"],
            "gold_answer": q["answer"], "gold_source": q["source"], "gold_pages": q["pages"],
            "llm": lab.LLM_MODEL, "created_at": datetime.now().isoformat(timespec="seconds"),
        }
        t0 = time.time()
        docs = lab.retrieve(row["question"], lab.stage_of(v))  # 검색(리랭커 포함)은 한 번만
        search_sec = time.time() - t0
        for attempt in range(TRIES):
            t1 = time.time()
            try:
                row.update(lab.ask(row["question"], v, docs=docs))
                row["seconds"] = round(search_sec + time.time() - t1, 2)  # 검색 + 답 (기다린 시간 빼고)
                row.pop("error", None)
                break
            except Exception as e:  # 한도 초과 등
                row["error"] = str(e)[:300]
                if attempt < TRIES - 1:  # 마지막 실패 뒤에는 기다리지 않음
                    time.sleep(20 * (attempt + 1))
        fp.write(json.dumps(row, ensure_ascii=False) + "\n")
        fp.flush()
        if n % 10 == 0 or n == len(todo):
            print(f"  {n}/{len(todo)}", flush=True)

rows = [json.loads(line) for line in open(out, encoding="utf-8")]
ok = {(r["id"], r["version"]) for r in rows if "error" not in r}
left = {(r["id"], r["version"]) for r in rows if "error" in r} - ok  # 나중에 다시 받아 채운 건 빼고
print(f"저장: {out}  (답 {len(ok)}개, 아직 실패 {len(left)}개)")
