"""이 봇용 문항 만들기: 금융 문서에서 "계산형" · "합치기형" 질문 후보를 LLM으로 만들고, 사람이 훑어볼 확인표를 쓴다.

- 계산형: 규칙(이율 · 한도 · 기간 · 수수료)이 든 조각 하나 + 질문에 주어진 숫자 → 계산한 값이 정답.
  LLM이 낸 계산식(expr)을 agent.calculate로 다시 계산해 정답 문장에 그 값이 있는지 코드로 확인한다.
- 합치기형: 같은 문서의 서로 다른 쪽 조각 두 개 → 두 조각을 다 봐야 답이 나오는 질문.
  각 조각에서 쓴 근거 글(span_a · span_b)이 그 조각에 글자 그대로 있는지 코드로 확인한다.
- 정답은 문서에 글자 그대로는 없어야 한다 (의역 · 계산 · 합치기로만 나오는 답). 질문은 시험지가 아니라 문서에서 만든다.
- 조각은 이 봇 색인의 금융 조각을 DB에서 읽는다 (임베딩 안 씀). 12/21 week2 시험지는 그 전에 빌려 쓰던 v-table-01 버전 6 조각으로 만들었다.
- 결과 (data/는 git 제외):
    data/check/v-paraphrase-01-extra-cand.jsonl   후보 (시험지 모양 + kind · derivation · chunk_ids)
    data/check/v-paraphrase-01-extra-cand.md      사람이 훑어볼 확인표

실행 (레포 맨 위에서, .env에 DATABASE_URL · OPENAI_API_KEY):
    python v-paraphrase-01/make_questions.py --n 15     # 계산형 15 · 합치기형 15
"""

from __future__ import annotations

import argparse
import json
import random
import re
import sys
from collections import defaultdict
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from agent import calculate  # noqa: E402

load_dotenv(config.ROOT / ".env")
config.set_genre("finance")  # 프롬프트 · 출력 파일이 금융용이라, GENRE가 다른 장르여도 금융 조각만 읽는다 (후보 파일을 덮어쓰지 않게)

MODEL = "gpt-5.4-mini"  # 문항 만들기용 (봇 답 LLM과 다른 회사, 조금 더 좋은 모델)
RULE = re.compile(r"\d[\d,.]*\s*(?:%|퍼센트|만\s*원|억\s*원|천\s*원|원|개월|일|년|배|분의)")
BAD = re.compile(r"조각|문서|\d+쪽")  # 질문에 출처 말이 새면 버림
OUT = config.ROOT / "data" / "check" / "v-paraphrase-01-extra-cand.jsonl"


class CalcQ(BaseModel):
    usable: bool = Field(description="이 조각의 규칙 하나로 숫자를 계산해 답이 하나로 정해지는 질문을 만들 수 있으면 true")
    question: str = Field(description="상담 받는 사람이 자기 상황의 숫자(금액 · 날짜 · 기간)를 넣어 묻는 자연스러운 질문 (해요체)")
    rule_span: str = Field(description="계산에 쓴 규칙이 [조각]에 적힌 그대로의 글 (예: '연 5%의 민사 법정이율')")
    expr: str = Field(description="정답 값을 내는 계산식. 숫자와 + - * / ( )만 (예: '10000000 * 1.05')")
    answer: str = Field(description="정답 문장 (해요체, 짧게). 계산한 값을 쉼표 넣은 숫자로 포함 (예: '1,050만원(10,500,000원)을 갚으면 돼요')")


class JoinQ(BaseModel):
    usable: bool = Field(description="[조각 A]와 [조각 B]를 둘 다 봐야만 답이 하나로 정해지는 질문을 만들 수 있으면 true")
    question: str = Field(description="상담 받는 사람이 물을 법한 자연스러운 질문 (해요체). '조각' · '쪽'이라는 말은 쓰지 않는다")
    span_a: str = Field(description="답에 쓴 [조각 A]의 글 그대로 (짧게)")
    span_b: str = Field(description="답에 쓴 [조각 B]의 글 그대로 (짧게)")
    answer: str = Field(description="두 조각을 합친 정답 문장 (해요체, 짧게)")


CALC_PROMPT = """아래는 금융 안내 문서의 한 조각입니다.
할 일: 이 조각에 있는 규칙(이율 · 한도 · 수수료 · 기간 · 비율) 하나를 써서, 질문한 사람의 숫자로 계산해야 답이 나오는 질문을 만드세요.
- 질문에 계산에 필요한 숫자(빌린 금액 · 예금액 · 날짜 등)를 넣습니다. 정답 값은 조각에 글자 그대로 있으면 안 됩니다 (계산해야 나와야 함).
- 정답이 하나로 정해져야 합니다. 조건이 여러 경우로 갈리면 질문에 그 조건을 밝힙니다. 계산할 규칙이 없으면 usable=false.
- 규칙을 원래 대상에만 씁니다 (다른 상품 · 사례의 숫자를 빌려 "~라고 가정하면"으로 묻지 않음). 한도와의 차이처럼 뺄셈만 하는 뻔한 질문은 만들지 않습니다.
- 질문에 '조각' · '문서' · '쪽'이라는 말을 쓰지 않습니다. 묻는 것은 하나만.
[문서] {source} {page}쪽
[조각]
{text}"""

JOIN_PROMPT = """아래는 같은 금융 안내 문서의 서로 다른 두 쪽 조각입니다.
할 일: 두 조각을 둘 다 봐야만 답이 나오는 질문을 만드세요 (예: 조건은 A에, 금액은 B에 있음). 한 조각만으로 답이 나오면 usable=false.
- 정답이 하나로 정해져야 합니다. 질문은 문서를 안 본 사람이 물을 법하게 씁니다.
- 서로 상관없는 두 가지를 "각각" 묻는 질문은 만들지 않습니다. 한 가지 상황에 대한 질문이어야 합니다.
- 질문에 '조각' · '문서' · '쪽'이라는 말을 쓰지 않습니다.
- span_a · span_b는 각 조각에 적힌 그대로 옮깁니다.
[문서] {source}
[조각 A] {page_a}쪽
{text_a}
[조각 B] {page_b}쪽
{text_b}"""


def chunks() -> list[dict]:
    from retrieval import WHERE, _connect, _key

    rows = _connect().execute(f"select id, source, page, chunk_type, content from chatbot.chunk where {WHERE} and chunk_type <> '그림'",
                              _key()).fetchall()
    return [{"chunk_id": i, "source": s, "page": p, "chunk_type": ct, "text": t} for i, s, p, ct, t in rows]


def round_robin(groups: dict[str, list], rng: random.Random) -> list:
    """문서마다 돌아가며 하나씩 (한 문서에 몰리지 않게)."""
    pools = {k: rng.sample(v, len(v)) for k, v in groups.items()}
    out = []
    while any(pools.values()):
        for k in sorted(pools):
            if pools[k]:
                out.append(pools[k].pop())
    return out


def calc_candidates(cs: list[dict], rng: random.Random) -> list[dict]:
    by_doc = defaultdict(list)
    for c in cs:
        if len(RULE.findall(c["text"])) >= 1 and len(c["text"]) >= 150:
            by_doc[c["source"]].append(c)
    return round_robin(by_doc, rng)


def join_candidates(cs: list[dict], rng: random.Random) -> list[tuple[dict, dict]]:
    """같은 문서, 1~3쪽 떨어진 두 조각 (둘 다 숫자 규칙이 있음)."""
    by_doc = defaultdict(list)
    for c in cs:
        if RULE.search(c["text"]) and len(c["text"]) >= 150:
            by_doc[c["source"]].append(c)
    pairs = defaultdict(list)
    for doc, xs in by_doc.items():
        for a in xs:
            for b in xs:
                if 1 <= b["page"] - a["page"] <= 3:
                    pairs[doc].append((a, b))
    return round_robin(pairs, rng)


def nums(text: str) -> set[str]:
    return {n.replace(",", "") for n in re.findall(r"\d[\d,]*", text)}


def make_calc(client, c: dict) -> dict | None:
    r = client.responses.parse(model=MODEL, reasoning={"effort": "low"}, text_format=CalcQ,
                               input=CALC_PROMPT.format(source=c["source"], page=c["page"], text=c["text"]))
    q = r.output_parsed
    if not q or not q.usable or q.rule_span.strip() not in c["text"] or BAD.search(q.question):
        return None
    value = calculate(q.expr)
    if value.startswith("계산 오류") or value.replace(",", "") not in nums(q.answer) and value not in q.answer:
        return None  # LLM이 쓴 정답 값과 다시 계산한 값이 다름
    if value in c["text"] or value.replace(",", "") in nums(c["text"]):
        return None  # 정답 값이 조각에 그대로 있으면 계산형이 아님
    return {"kind": "계산", "text": q.question, "gold_answer": q.answer, "goldFacts": [{"text": value, "required": True}],
            "gold_source": c["source"], "gold_pages": [c["page"]], "chunk_ids": [c["chunk_id"]],
            "derivation": f"{q.rule_span} → {q.expr} = {value}"}


def make_join(client, a: dict, b: dict) -> dict | None:
    r = client.responses.parse(model=MODEL, reasoning={"effort": "low"}, text_format=JoinQ,
                               input=JOIN_PROMPT.format(source=a["source"], page_a=a["page"], text_a=a["text"], page_b=b["page"], text_b=b["text"]))
    q = r.output_parsed
    if not q or not q.usable or not q.span_a.strip() or not q.span_b.strip() or BAD.search(q.question):
        return None
    if q.span_a.strip() not in a["text"] or q.span_b.strip() not in b["text"]:
        return None
    return {"kind": "합치기", "text": q.question, "gold_answer": q.answer, "goldFacts": [{"text": q.span_a, "required": True}, {"text": q.span_b, "required": True}],
            "gold_source": a["source"], "gold_pages": [a["page"], b["page"]], "chunk_ids": [a["chunk_id"], b["chunk_id"]],
            "derivation": f"A {a['page']}쪽 '{q.span_a}' + B {b['page']}쪽 '{q.span_b}'"}


def review(rows: list[dict], path: Path) -> None:
    lines = ["# v-paraphrase-01 계산 · 합치기 문항 후보", ""]
    for r in rows:
        lines += [f"## {r['id']} ({r['kind']})", f"- 질문: {r['text']}", f"- 정답: {r['gold_answer']}", f"- 풀이: {r['derivation']}",
                  f"- 근거: {r['gold_source']} {', '.join(map(str, r['gold_pages']))}쪽", ""]
    path.write_text("\n".join(lines), encoding="utf-8")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=15, help="계산형 · 합치기형 각각 몇 개")
    ap.add_argument("--seed", type=int, default=0)
    ap.add_argument("--tries", type=int, default=3, help="개수 x 이만큼까지 후보를 봄")
    args = ap.parse_args()
    from openai import OpenAI

    client, rng = OpenAI(), random.Random(args.seed)
    cs = chunks()
    rows: list[dict] = []
    for kind, cands, make in (("계산", calc_candidates(cs, rng), lambda c: make_calc(client, c)),
                              ("합치기", join_candidates(cs, rng), lambda p: make_join(client, *p))):
        got, tried = 0, 0
        for c in cands:
            if got >= args.n or tried >= args.n * args.tries:
                break
            tried += 1
            try:
                q = make(c)
            except Exception as e:  # 한 후보 실패는 건너뜀
                print(f"  건너뜀: {e}", flush=True)
                continue
            if q:
                got += 1
                q["id"] = f"PARA-{'CALC' if kind == '계산' else 'JOIN'}-{got:02d}"
                rows.append(q)
                print(f"{q['id']} {q['text'][:60]}", flush=True)
        print(f"{kind}: {got}개 (후보 {tried}개 봄)")
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with OUT.open("w", encoding="utf-8") as f:
        for r in rows:
            f.write(json.dumps({"id": r["id"], "type": "short", **{k: v for k, v in r.items() if k != "id"}}, ensure_ascii=False) + "\n")
    review(rows, OUT.with_suffix(".md"))
    print(f"결과: {OUT}\n확인표: {OUT.with_suffix('.md')}")


if __name__ == "__main__":
    main()
