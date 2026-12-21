"""그림 문항 만들기: 장르마다 그림 조각(OCR 글 있는 것)에서 "그림 속에만 있는 값"을 묻는 질문을 LLM으로 만들고, 사람이 훑어볼 확인표를 쓴다.

- 후보: chunk_type='그림'이고 OCR 글(id가 -o)이 붙은 조각 중 OCR 글에 숫자가 있는 것. 문서마다 돌아가며 골라 한 문서에 몰리지 않게.
- 정답은 OCR 글에 그대로 있는 글(answer_span)이어야 하고, 그림 주변 글에는 없어야 한다 (그림을 읽어야만 답할 수 있게). 코드로 확인한다.
- 질문은 시험지가 아니라 문서에서 만든다 (시험지 문항을 보지 않음).
- 결과 (data/는 git 제외):
    data/check/v-table-01-fig-<장르>.jsonl        시험지 모양 (id · text · gold_answer · goldFacts · gold_source · gold_pages + chunk_id)
    data/check/fig-review/<장르>.md                사람이 훑어볼 확인표 (질문 · 정답 · OCR 글 · 쪽 이미지)
    data/check/fig-review/<장르>/<id>.png          정답 쪽 이미지

실행 (레포 맨 위에서, 색인을 먼저):
    python v-table-01/make_fig_questions.py --genre commerce          # 10문항
    python v-table-01/make_fig_questions.py --genre all --n 10
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from textprep import FIG_OCR_MARK  # noqa: E402

load_dotenv(config.ROOT / ".env")

MODEL = "gpt-5.4-mini"  # 문항 만들기용 (봇 답 LLM과 다르게, 조금 더 좋은 모델)
MAX_TRIES = 3  # 문항 하나당 후보 조각을 이만큼 더 본다 (쓸 수 없는 그림이 섞여 있어서)
DIGIT = re.compile(r"\d")


class FigQ(BaseModel):
    usable: bool = Field(description="그림 속 글만 보고 답이 하나로 정해지는 질문을 만들 수 있으면 true")
    question: str = Field(description="이 분야 안내를 찾는 사람이 물을 법한 자연스러운 질문 (해요체). '그림' · 'OCR' · '표'라는 말은 쓰지 않는다")
    answer: str = Field(description="정답 문장 (해요체, 짧게)")
    answer_span: str = Field(description="정답 값이 [그림 속 글]에 적힌 그대로의 글 조각 (예: '7,000', '15cm 이상')")


PROMPT = """아래는 공공 안내 문서({genre})의 한 쪽에 있는 그림입니다.
[주변 글]은 그림 바깥의 본문이고, [그림 속 글]은 그림 안 글자를 OCR로 읽은 것입니다 (줄 순서가 섞이거나 글자가 틀릴 수 있음).

할 일: [그림 속 글]에만 있고 [주변 글]에는 없는 값(금액 · 기간 · 수치 · 기준 · 단계 이름 등) 하나를 묻는 질문을 만드세요.
- 정답은 하나로 정해져야 합니다. OCR이 깨져서 값이 어느 항목의 것인지 확실하지 않으면 usable=false.
- 질문은 문서를 안 본 사람이 물을 법하게, 무엇에 대한 값인지 충분히 밝혀서 씁니다 (예: "2026년 소상공인 정책자금 중 신용취약자금은 얼마나 공급돼요?").
- answer_span은 [그림 속 글]에 적힌 그대로 옮깁니다.

[문서] {source} {page}쪽
[주변 글]
{near}

[그림 속 글]
{ocr}"""


def candidates() -> list[dict]:
    """이 장르의 OCR 그림 조각 중 숫자가 있는 것. 문서마다 돌아가며 늘어놓는다."""
    from retrieval import WHERE, PgStore, _key

    store = PgStore(embeddings=object())
    with store.conn.cursor() as cur:
        cur.execute(f"select id, source, page, content from chatbot.chunk where {WHERE} and chunk_type = '그림'"
                    " and id like '%%-o%%' order by source, page, id", _key())
        rows = cur.fetchall()
    by_doc: dict[str, list[dict]] = {}
    for cid, source, page, content in rows:
        near, _, ocr = content.partition(FIG_OCR_MARK)
        if len(ocr.strip()) >= 20 and DIGIT.search(ocr):
            by_doc.setdefault(source, []).append({"chunk_id": cid, "source": source, "page": page,
                                                  "near": near.strip(), "ocr": ocr.strip()})
    out, docs = [], list(by_doc.values())
    while any(docs):  # 문서마다 하나씩 돌아가며
        for d in docs:
            if d:
                out.append(d.pop(0))
    return out


def make_one(client, c: dict) -> FigQ | None:
    r = client.responses.parse(
        model=MODEL, reasoning={"effort": "low"}, text_format=FigQ,
        input=PROMPT.format(genre=config.GENRE, source=c["source"], page=c["page"], near=c["near"] or "(없음)", ocr=c["ocr"]),
    )
    q = r.output_parsed
    if not q or not q.usable:
        return None
    span = q.answer_span.strip()
    # 정답이 그림 속 글에 그대로 있고, 주변 글에는 없어야 한다 (그림을 읽어야만 답함)
    if not span or span not in c["ocr"] or span in c["near"]:
        return None
    return q


def render_page(source: str, page: int, out: Path) -> None:
    import fitz

    with fitz.open(config.PDF_DIR / source) as doc:
        doc[page - 1].get_pixmap(dpi=80).save(out)


def run(genre: str, n: int) -> None:
    from openai import OpenAI

    config.set_genre(genre)
    client = OpenAI()
    review_dir = config.ROOT / "data" / "check" / "fig-review"
    img_dir = review_dir / genre
    img_dir.mkdir(parents=True, exist_ok=True)
    pool = candidates()
    print(f"== {genre}: 후보 그림 조각 {len(pool)}개 ==", flush=True)
    made, tried = [], 0
    for c in pool:
        if len(made) >= n or tried >= n * (MAX_TRIES + 1):
            break
        tried += 1
        q = make_one(client, c)
        if not q:
            print(f"  - {c['chunk_id']}: 건너뜀", flush=True)
            continue
        qid = f"FIG-{config.ID_PREFIX.upper()}-{len(made) + 1:02d}"
        made.append({"id": qid, "kind": "그림", "type": "short", "text": q.question, "gold_answer": q.answer,
                     "goldFacts": [{"text": q.answer_span, "required": True}], "gold_source": c["source"],
                     "gold_pages": [c["page"]], "chunk_id": c["chunk_id"], "near": c["near"], "ocr": c["ocr"]})
        render_page(c["source"], c["page"], img_dir / f"{qid}.png")
        print(f"  + {qid} {c['chunk_id']}: {q.question} → {q.answer_span}", flush=True)

    out = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-fig-{genre}.jsonl"
    with out.open("w", encoding="utf-8") as f:
        for m in made:
            f.write(json.dumps({k: v for k, v in m.items() if k not in ("near", "ocr")}, ensure_ascii=False) + "\n")
    lines = [f"# 그림 문항 확인표: {genre} ({len(made)}개, {MODEL})", "",
             "각 문항에서 확인할 것: 쪽 이미지의 그림에 정답 값이 있나 · 질문이 그 값 하나를 묻나 · 주변 본문만 보고는 답할 수 없나.",
             "고칠 문항은 맨 위 [ ]에 x 대신 '고침:'이나 '빼기'를 적어 주세요.", ""]
    for m in made:
        lines += [f"## [ ] {m['id']} · {m['gold_source']} {m['gold_pages'][0]}쪽 · `{m['chunk_id']}`", "",
                  f"- 질문: {m['text']}", f"- 정답: {m['gold_answer']} (그림 속 값: `{m['goldFacts'][0]['text']}`)", "",
                  f"![]({genre}/{m['id']}.png)", "", "<details><summary>그림 속 글 (OCR)</summary>", "", "```",
                  m["ocr"][:1500], "```", "", "</details>", ""]
    (review_dir / f"{genre}.md").write_text("\n".join(lines), encoding="utf-8")
    print(f"완료: {len(made)}문항 → {out}\n확인표: {review_dir / (genre + '.md')}", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--genre", choices=(*config.GENRES, "all"), default=config.GENRE)
    ap.add_argument("--n", type=int, default=10)
    args = ap.parse_args()
    for g in (config.GENRES if args.genre == "all" else [args.genre]):
        run(g, args.n)


if __name__ == "__main__":
    main()
