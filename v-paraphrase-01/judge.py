"""숫자 정답이 없는 문항을 LLM으로 맞음 · 틀림 판정한다 (봇이 의도대로 맞게 답했는지 보려는 것, MARKER 채점 아님).

- 대상: 결과 파일에서 behavior가 '답함 (숫자 정답 없음)'인 문항.
- 판정 LLM은 gpt-5.4-mini (개인 키, .env OPENAI_API_KEY). 봇 답 LLM(Gemini · Qwen)과 다른 회사.
- 기준: 모범 답의 핵심 결론과 같으면 맞음. 표현 · 의역 · 덧붙인 설명은 상관없고, 결론이 다르거나 모범 답과 어긋나는 내용이 있으면 틀림.
- 결과는 그 결과 파일의 각 줄에 judge 칸으로 써 넣는다 (compare.py가 읽음). 이미 판정한 줄은 건너뜀.

실행 (레포 맨 위에서):
    python v-paraphrase-01/judge.py data/check/<결과>.jsonl [<결과2>.jsonl ...]
    python v-paraphrase-01/judge.py --genre education data/check/<교육 결과>.jsonl   # 결과를 낸 장르와 맞춰서 (check.py처럼)
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from common import genre as genres  # noqa: E402
from check import behavior, questions  # noqa: E402

load_dotenv(config.ROOT / ".env")

MODEL = "gpt-5.4-mini"
NO_NUM = "답함 (숫자 정답 없음)"


class Verdict(BaseModel):
    verdict: Literal["맞음", "틀림"] = Field(description="봇 답의 결론이 모범 답과 같으면 맞음")
    reason: str = Field(description="한 문장 이유")


PROMPT = """{genre} 상담 질문에 대한 챗봇 답이 모범 답과 결론이 같은지 판정하세요.
- 표현이 다르거나 쉬운 말로 바꾸거나 설명을 덧붙인 것은 괜찮습니다 (맞음).
- 결론(예/아니요, 해야 하는 일, 대상 여부, 기간 · 금액)이 모범 답과 다르거나, 모범 답과 어긋나는 내용이 있으면 틀림입니다.
- 모범 답의 핵심 중 일부만 말했으면, 빠진 부분이 질문의 핵심이면 틀림, 곁가지면 맞음.
[질문] {question}
[모범 답] {gold}
[챗봇 답] {answer}"""


def judge(client, row: dict) -> dict:
    r = client.responses.parse(model=MODEL, reasoning={"effort": "low"}, text_format=Verdict,
                               input=PROMPT.format(genre=config.GENRE_KO[config.DOMAIN], question=row["question"], gold=row["gold"], answer=row["answer"]))
    v = r.output_parsed
    return {"verdict": v.verdict, "reason": v.reason, "model": MODEL}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("files", type=Path, nargs="+")
    genres.add_arg(ap)
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)
    from openai import OpenAI

    client = OpenAI()
    qs = {q["id"]: q for q in questions(None)}
    for path in args.files:
        rows = [json.loads(line) for line in path.open(encoding="utf-8")]
        n = 0
        missing = [row["id"] for row in rows if row["id"] not in qs]
        if missing:
            print(f"{path.name}: {config.GENRE} 시험지에 없는 문항 {len(missing)}개는 건너뜀 (--genre를 결과 장르와 맞춰 주세요): {missing[:3]}")
        for row in rows:
            if row["id"] not in qs or "judge" in row or behavior(qs[row["id"]], {"answer": row["answer"], "meta": row}) != NO_NUM:
                continue
            row["judge"] = judge(client, row)
            n += 1
            print(f"{row['id']:<14} {row['judge']['verdict']}  {row['judge']['reason'][:70]}", flush=True)
        path.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
        print(f"{path.name}: {n}개 판정\n")


if __name__ == "__main__":
    main()
