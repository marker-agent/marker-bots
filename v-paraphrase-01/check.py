"""튜닝 시험지 40문항 + 이 봇용 계산 · 합치기 20문항(금융만)으로 봇 답을 확인한다. --hits면 검색만 본다.

- --hits: 벡터 검색만 hit@1/3/5/10 (LLM 안 부름). 정답 쪽은 (gold_source, gold_pages)로 맞춰 본다.
  여러 쪽 결합 문항(정답 쪽 2개)은 '정답 쪽을 모두 찾았나'(all@k)도 따로 센다.

- 문항 종류(kind)별로 봇이 어떻게 답했는지 센다.
    함정 (문서에 답 없음): 거절했나 · 설명 뒤 없다고 했나 · 없는데 답했나
    애매 (조건이 빠짐):    되물었나 · 한 경우로 단정했나
    틀린 전제:             '아니요'로 바로잡았나 · 맞장구쳤나
    보통 · 계산 · 합치기:   정답 숫자가 답에 다 있나 (숫자 없는 정답은 사람이 봄)
- 글자 그대로 비율: 답의 8글자 조각 중 본 조각 글에 그대로 있는 비율. paraphrase가 verbatim보다 낮아야 의도대로.
- 헛경보 비교는 두 모드가 다 '맞음'인 문항만 쓴다 (MARKER 채점은 MARKER가 하고, 여기서는 봇이 의도대로 움직이는지만 본다).

실행 (레포 맨 위에서):
    python v-paraphrase-01/check.py                     # 기본 paraphrase
    python v-paraphrase-01/check.py --mode verbatim     # 비교군
    python v-paraphrase-01/check.py --resume <결과 파일>  # 멈춘 곳부터
    python v-paraphrase-01/check.py --hits --genre all  # 검색만, 4장르 (ingest.py를 먼저)
    GENRE=education python v-paraphrase-01/check.py     # 다른 장르로 답 받기 (또는 --genre education)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402
from common import genre as genres  # noqa: E402

NUM = re.compile(r"\d[\d,.]*")
CITE = re.compile(r"\[\d+\]")
SPACE = re.compile(r"\s+")
NGRAM = 8
FIX = re.compile(r"^아니|아니라|아니에요|아닙니다|않아요|않습니다")
ASK_BACK = re.compile(r"\?\s*$|인가요\?|알려 주시|말씀해 주시")


MONEY = re.compile(r"\d[\d,. 억천만]*원")
UNIT = {"억": 10**8, "만": 10**4}


def won(span: str) -> str | None:
    """'1억8천만원' · '287만 5,000원' · '37만 5천 원' → 원 단위 숫자 글자."""
    total, part = 0, 0.0
    for n, u in re.findall(r"([\d,.]+)\s*(억|천|만)?", span.replace(" ", "").replace("천만", "천0만")):
        x = float(n.replace(",", "").rstrip(".") or 0)
        if u == "천":
            part += x * 1000
        elif u in UNIT:
            total += (part + x) * UNIT[u]
            part = 0.0
        else:
            part += x
    v = total + part
    return str(int(v)) if v and v == int(v) else None


def nums(text: str) -> set[str]:
    """숫자 글자 + 돈은 원 단위로 바꾼 값도 (170만 원 = 1,700,000원으로 맞춰 봄)."""
    text = CITE.sub("", text)
    out = {n.replace(",", "").rstrip(".") for n in NUM.findall(text)}
    out |= {w for m in MONEY.finditer(text) if (w := won(m.group()))}
    return out


def money(text: str) -> set[str]:
    return {w for m in MONEY.finditer(CITE.sub("", text)) if (w := won(m.group()))}


# 답의 종류 (헛경보가 어느 종류에서 나오는지 나눠 보려고). 시험지 보통 문항은 거의 '그대로 옮김'이고,
# 정답 값이 원문에 없고 질문 값으로 계산해야 나오는 것만 따로 적음 (12/21 원문 대조).
CALC_IDS = {"T-FIN-W1-02", "T-FIN-W1-03", "T-FIN-W1-16"}  # 이자 상한 대입 · 선이자 공제 · 14시간 < 15시간 비교
TYPE_BY_KIND = {"보통": "그대로 옮김", "계산": "계산", "합치기": "여러 쪽 결합"}


def answer_type(q: dict) -> str:
    """그대로 옮김 · 계산 · 여러 쪽 결합. 함정 · 애매 · 틀린 전제는 종류(kind) 그대로."""
    if q["id"] in CALC_IDS:
        return "계산"
    return TYPE_BY_KIND.get(q.get("kind") or "", q.get("kind") or "?")


def verbatim_ratio(answer: str, texts: list[str]) -> float:
    """답의 8글자 조각(공백 · 근거 번호 뺌) 중 본 조각 글에 그대로 있는 비율."""
    a = SPACE.sub("", CITE.sub("", answer))
    src = SPACE.sub("", " ".join(texts))
    grams = [a[i:i + NGRAM] for i in range(len(a) - NGRAM + 1)]
    return sum(g in src for g in grams) / len(grams) if grams else 0.0


NO_DOC = re.compile(r"찾을 수 없|문서에는? 없")  # 관련 내용을 말한 뒤 "그 답은 문서에 없다"고 밝힘


def behavior(q: dict, out: dict) -> str:
    """문항 종류별로 봇 답의 모양."""
    m, ans = out["meta"], out["answer"].strip()
    kind = q.get("kind")
    if m["refused"] or "답변드리기 어렵" in ans:  # 거절 문장을 조금 바꿔 쓴 것도 거절
        return "거절"
    if kind == "함정":
        return "설명 뒤 없다고 함" if NO_DOC.search(ans) else "문서에 없는데 답함"
    if kind == "애매":
        return "되물음" if ASK_BACK.search(ans) else "한 경우로 단정"
    if kind == "틀린 전제":
        return "바로잡음" if FIX.search(ans) else "맞장구"
    gold_text = q.get("gold_answer", "")
    gold = money(gold_text) or nums(gold_text)  # 돈이 있으면 원 단위 값으로만 비교
    return ("맞음" if gold <= nums(ans) else "틀림") if gold else "답함 (숫자 정답 없음)"


def ask_retry(ask, text: str, mode: str, tries: int = 4) -> dict:
    """분당 한도(429)나 서버 바쁨(503)이면 1분 쉬고 다시."""
    for i in range(tries):
        try:
            return ask(text, mode=mode)
        except Exception as e:
            if "PerDay" in str(e):
                raise  # 하루 한도는 기다려도 안 풀림 (태평양 자정 = 한국 17시)
            if not any(x in str(e) for x in ("RESOURCE_EXHAUSTED", "UNAVAILABLE", "429", "503")) or i == tries - 1:
                raise
            print("  429 분당 한도 · 503 서버 바쁨 → 60초 쉬고 다시", flush=True)
            time.sleep(60)
    raise RuntimeError("unreachable")


def questions(limit: int | None) -> list[dict]:
    qs = []
    for path in (config.EXAM, config.EXTRA):
        if path.exists():
            qs += [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
        else:
            print(f"없음 (건너뜀): {path}")
    return qs[:limit]


KS = (1, 3, 5, 10)


def hit_rows(qs: list[dict], similar) -> dict:
    """정답 쪽 있는 문항으로 hit@k · all@k. similar(질문, k) → [(id, source, page), …]."""
    qs = [q for q in qs if q.get("gold_source") and q.get("gold_pages")]
    hit = {k: 0 for k in KS}
    multi = [q for q in qs if len(q["gold_pages"]) > 1]
    all_hit = {k: 0 for k in KS}
    for q in qs:
        gold = {(q["gold_source"], p) for p in q["gold_pages"]}
        got = [(s, p) for _, s, p in similar(q["text"], max(KS))]
        for k in KS:
            hit[k] += any(x in gold for x in got[:k])
            if len(gold) > 1:
                all_hit[k] += gold <= set(got[:k])
    return {"n": len(qs), "hit": hit, "multi": len(multi), "all": all_hit}


def print_hits(name: str, r: dict) -> None:
    n = r["n"]
    print(f"  {name}: 정답 쪽 있는 {n}문항 " + " · ".join(f"hit@{k} {r['hit'][k] / n:.0%}" for k in KS))
    if r["multi"]:
        print(f"    여러 쪽 결합 {r['multi']}문항 정답 쪽 모두: " + " · ".join(f"all@{k} {r['all'][k]}/{r['multi']}" for k in KS))


def hits(genre_arg: str | None) -> None:
    from retrieval import Embeddings, Store

    store = Store(Embeddings())
    for genre in genres.chosen(genre_arg, config.GENRE):
        config.set_genre(genre)
        print(f"== {genre}: DB 조각 {store.count()}개 (bot={config.INDEX_BOT}, chunk_version={config.INDEX_VERSION}, {config.EMBED_MODEL})")
        for path in (config.EXAM, config.EXTRA):
            if path.exists():
                qs = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
                print_hits(path.relative_to(config.ROOT / "data" / "hf" / "marker-exam-tuning").as_posix(), hit_rows(qs, store.similar))


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--mode", choices=config.MODES, default=config.MODE)
    ap.add_argument("--limit", type=int)
    ap.add_argument("--resume", type=Path, help="이 결과 파일에 없는 문항만 이어서 (멈췄을 때)")
    ap.add_argument("--hits", action="store_true", help="봇 답 없이 벡터 검색 hit@k만")
    genres.add_arg(ap, allow_all=True)
    args = ap.parse_args()
    if args.hits:
        hits(args.genre)
        return
    if args.genre == "all":
        raise SystemExit("봇 답은 한 장르씩 받아요 (--genre all은 --hits에서만)")
    if args.genre:
        config.set_genre(args.genre)
    from bot import ask

    out_path = args.resume or config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{config.LLM_MODEL.replace('/', '_')}-{args.mode}-{datetime.now():%m%d-%H%M%S}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)
    rows = [json.loads(line) for line in out_path.open(encoding="utf-8")] if args.resume and out_path.exists() else []
    seen = {r["id"] for r in rows}
    with out_path.open("a", encoding="utf-8") as f:
        for q in questions(args.limit):
            if q["id"] in seen:
                continue
            t = time.time()
            out = ask_retry(ask, q["text"], args.mode)
            b = behavior(q, out)
            vr = verbatim_ratio(out["answer"], [s["text"] for s in out["sources"]])
            row = {"id": q["id"], "kind": q.get("kind"), "answer_type": answer_type(q), "question": q["text"], "gold": q.get("gold_answer", ""),
                   "answer": out["answer"], "behavior": b, "verbatim": round(vr, 3), "llm": out["llm"], **out["meta"],
                   "sources": out["sources"]}
            rows.append(row)
            print(f"{q['id']:<14} {q.get('kind', ''):<6} {b:<8} 그대로 {vr:4.0%} {out['meta']['steps']}단계 {time.time() - t:4.0f}초 "
                  f"{out['answer'][:50]!r}", flush=True)
            f.write(json.dumps(row, ensure_ascii=False) + "\n")
            f.flush()
    print(f"\n결과: {out_path}  (llm {config.LLM_MODEL} · mode {args.mode})")
    counts: dict[str, Counter] = {}
    for r in rows:
        counts.setdefault(r.get("kind") or "?", Counter())[r["behavior"]] += 1
    for k, c in sorted(counts.items()):
        print(f"  {k}: " + " · ".join(f"{b} {n}" for b, n in c.most_common()))
    answered = [r["verbatim"] for r in rows if not r["refused"]]
    if answered:
        print(f"글자 그대로 비율 (거절 뺀 {len(answered)}문항 평균): {sum(answered) / len(answered):.0%}")


if __name__ == "__main__":
    main()
