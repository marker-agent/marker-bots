"""금융 공통 30을 v3 봇의 POST /chat에 하나씩 묻고, 답을 MARKER 답 파일 모양(jsonl)으로 저장한다.
(v2-finance/collect_answers.py와 같은 방식. v2 답은 그쪽 스크립트로 받는다)

실행 (레포 맨 위에서):
    python v3-finance/collect_answers.py --out data/answers/v3-woong3e-run1.jsonl
    python v3-finance/collect_answers.py --out data/answers/v3-woong3e-run2.jsonl   # 흔들림 재기

- 서버를 따로 켜지 않고 FastAPI TestClient로 그 봇 폴더의 app.py `/chat`을 부른다 (요청 · 응답은 서버와 같음).
- 한 줄 모양은 marker agent/connect/run_ask.py 답 파일과 같은 칸(id, version, botName, question, gold_*, answer,
  sources, llm)이라 marker m0(judge/run_m0.py)에 그대로 넣을 수 있다. data/는 git 제외.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
QUESTIONS = ROOT / "data" / "allganize" / "finance" / "questions_finance.jsonl"
VERSIONS = {"v3-finance": "v3-finance"}
BOT_DIRS = {"v3-finance": "v3-finance"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--bot", choices=list(VERSIONS), default="v3-finance")
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--limit", type=int)
    p.add_argument("--resume", action="store_true", help="--out에 이미 성공한 질문은 건너뛰고 실패한 것만 다시 묻기")
    p.add_argument("--sleep", type=float, default=0, help="질문 사이 쉬는 초 (Gemini 분당 한도용)")
    a = p.parse_args()

    bot_dir = ROOT / BOT_DIRS[a.bot]
    sys.path.insert(0, str(bot_dir))
    os.chdir(bot_dir)
    from app import app  # noqa: E402  (봇 폴더의 app.py)
    from fastapi.testclient import TestClient

    client = TestClient(app, raise_server_exceptions=False)
    questions = [json.loads(line) for line in open(QUESTIONS, encoding="utf-8")][: a.limit]
    a.out = a.out if a.out.is_absolute() else ROOT / a.out
    a.out.parent.mkdir(parents=True, exist_ok=True)
    done = {}
    if a.resume and a.out.exists():
        done = {r["id"]: r for r in map(json.loads, open(a.out, encoding="utf-8")) if "error" not in r}
    with open(a.out, "w", encoding="utf-8") as fp:
        for q in questions:
            if q["qid"] in done:
                fp.write(json.dumps(done[q["qid"]], ensure_ascii=False) + "\n")
                continue
            time.sleep(a.sleep)
            start = time.time()
            r = client.post("/chat", json={"message": q["question"]})
            row = {
                "id": q["qid"], "botName": "woong3e", "version": VERSIONS[a.bot], "type": "short",
                "question": q["question"], "context_type": q["context_type"],
                "gold_answer": q["target_answer"], "gold_source": q["target_file_name"],
                "gold_pages": [int(q["target_page_no"])], "latency_sec": round(time.time() - start, 2),
            }
            if r.status_code == 200:
                row.update({k: r.json().get(k) for k in ("answer", "sources", "llm")})
            else:
                row["error"] = f"{r.status_code} {r.text[:400]}"
            fp.write(json.dumps(row, ensure_ascii=False) + "\n")
            fp.flush()
            print(q["qid"], r.status_code, row["latency_sec"], (row.get("answer") or row.get("error", ""))[:40].replace("\n", " "))


if __name__ == "__main__":
    main()
