"""금융 공통 30을 봇의 POST /chat에 하나씩 묻고, 답을 MARKER 답 파일 모양(jsonl)으로 저장한다.

실행 (레포 맨 위에서):
    python v2-finance/collect_answers.py --bot v2-finance --out data/answers/v2-run1.jsonl
    python v2-finance/collect_answers.py --bot v2-finance --out data/answers/v2-run2.jsonl   # 흔들림 재기
    python v2-finance/collect_answers.py --bot v1-gemma --out data/answers/v1g-run1.jsonl     # v1 검색 + Gemma
    python v2-finance/collect_answers.py --bot v1-woong3e --out data/answers/v1-run1.jsonl   # v1 그대로 (Gemini, GOOGLE_API_KEY 필요)

v2 봇의 답변 LLM은 gemini-3.5-flash-lite가 기본이에요. V2_LLM=gemma 를 앞에 붙이면 Gemma로 받아요 (곁가지 실험).

--bot v1-gemma: v2 봇의 /chat을 쓰되 검색만 v1(벡터 위 1개)으로, LLM은 Gemma로 바꾼 측정용 실행 (곁가지 실험).
  프롬프트 · 조각 1개 · LLM(Gemma)은 v2와 같아서 v2와의 차이가 BM25 하나로만 남는다. v1-woong3e/ 코드는 안 건드림.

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
VERSIONS = {"v1-woong3e": "v1-finance", "v1-gemma": "v1-finance", "v2-finance": "v2-finance"}
BOT_DIRS = {"v1-woong3e": "v1-woong3e", "v1-gemma": "v2-finance", "v2-finance": "v2-finance"}


def main() -> None:
    p = argparse.ArgumentParser()
    p.add_argument("--bot", choices=list(VERSIONS), required=True)
    p.add_argument("--out", type=Path, required=True)
    p.add_argument("--limit", type=int)
    p.add_argument("--resume", action="store_true", help="--out에 이미 성공한 질문은 건너뛰고 실패한 것만 다시 묻기")
    p.add_argument("--sleep", type=float, default=0, help="질문 사이 쉬는 초 (Gemini 분당 한도용)")
    a = p.parse_args()

    if a.bot == "v1-gemma":
        os.environ["V2_LLM"] = "gemma"  # v1 검색 + Gemma 측정용 (bot을 불러오기 전에)
    bot_dir = ROOT / BOT_DIRS[a.bot]
    sys.path.insert(0, str(bot_dir))
    os.chdir(bot_dir)
    from app import app  # noqa: E402  (봇 폴더의 app.py)
    from fastapi.testclient import TestClient

    if a.bot == "v1-gemma":
        import bot  # v2-finance/bot.py (app이 이미 불러옴)

        hs = bot.search
        hs.search = lambda question, k=1: [hs.docs[i] for i in hs.vector_ids(question, k)]  # v1 검색: 벡터만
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
                "id": q["qid"], "botName": "woong3e-gemma" if a.bot == "v1-gemma" else "woong3e", "version": VERSIONS[a.bot], "type": "short",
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
