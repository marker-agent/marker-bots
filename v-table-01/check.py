"""확인: 튜닝 시험지(장르는 config.GENRE, 40문항)로 (1) 검색 hit@k (LLM 안 부름) 또는 (2) 봇 답을 풀어 LLM 없는 지표를 잰다. 채점은 MARKER가.

정답 쪽은 (gold_source, gold_pages)로 맞춰 본다 (봇마다 다른 chunk_id 말고).
--answers 지표:
- 고른 조각 맞음: 고른 근거 조각(답에서 [1])이 정답 쪽인가 (rank면 hit@1과 같음). 정답 종류별로도 (data/check/v-table-01-route-gold.json의 글 · 표 · 그림)
- hit@5 · 근거 맞음 (답에 단 근거 번호 중 정답 쪽이 있나) · 함정 거절 · 함정 아닌데 거절 · 시간
- 숫자 맞음: 정답에 있는 숫자가 답에 모두 있나 (쉼표 무시, 숫자 없는 정답은 뺌). 예/아니요 맞음: 정답이 네/아니요로 시작하면 같은지
  (v-supreme-01 · v-numeric-01과 같은 기준. 제대로 된 채점은 MARKER가)

실행 (레포 맨 위에서, ingest.py를 먼저):
    python v-table-01/check.py                                   # 검색 hit@k
    python v-table-01/check.py --answers --limit 5               # 봇 답 (Ollama gemma4:e2b)
    python v-table-01/check.py --answers --selector decisions --table-mode keep --extra data/check/img5.jsonl
결과는 data/check/v-table-01-<LLM>-<고르기>-<표 모드>-<그림 모드>-<시각>.jsonl (git 제외)
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402

KS = (1, 3, 5, 10)
NUM = re.compile(r"\d[\d,]*(?:\.\d+)?")


CITE = re.compile(r"\[\d+(?:\s*,\s*\d+)*\]")


def nums(text: str) -> set[str]:
    """글 속 숫자 (쉼표 무시). 근거 번호 [1] · [1, 2]는 숫자로 세지 않는다."""
    return {n.replace(",", "") for n in NUM.findall(CITE.sub(" ", text or ""))}


def norm_fact(text: str) -> str:
    """한글 · 영문 · 숫자만 남긴다 (띄어쓰기 · 쉼표 · ①② · 괄호 무시)."""
    return re.sub(r"[^0-9A-Za-z가-힣]", "", text or "")


def fact_ok(q: dict, answer: str) -> bool | None:
    """goldFacts가 짧은 값(15자 이하)뿐이면 답에 모두 들어 있나. 긴 문장 사실이면 None (사람 · MARKER가 봄).
    숫자가 있는 값은 그 숫자들이 답에 모두 있나로 (200p이상 ↔ 200dpi 이상), 숫자가 없으면 글자로 (체불임금확정)."""
    facts = [f["text"] for f in q.get("goldFacts") or [] if f.get("required", True)]
    if not facts or any(len(norm_fact(f)) > 15 for f in facts):
        return None
    body = CITE.sub(" ", answer or "")
    return all(nums(f) <= nums(body) if nums(f) else norm_fact(f) in norm_fact(body) for f in facts)


def yesno_of(text: str) -> str | None:
    m = re.match(r"\s*(네|아니요|아니오)", text or "")
    return None if not m else ("네" if m.group(1) == "네" else "아니요")


def retrieval_check() -> None:
    from retrieval import PgStore

    store = PgStore()
    print(f"DB 조각 {store.count()}개 (bot={config.BOT_NAME}, chunk_version={config.CHUNK_VERSION})")
    qs = [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()]
    qs = [q for q in qs if q.get("gold_source") and q.get("gold_pages")]
    hits = {k: 0 for k in KS}
    by_doc: dict[str, list[int]] = {}
    by_table = 0  # 위 5개 중 정답 쪽 조각이 표 조각인 문항
    for q in qs:
        gold = {(q["gold_source"], p) for p in q["gold_pages"]}
        rows = store.similar(q["text"], max(KS))
        got = [(s, p) for _, s, p, _ in rows]
        for k in KS:
            hits[k] += any(x in gold for x in got[:k])
        by_doc.setdefault(q["gold_source"][:7], []).append(any(x in gold for x in got[:5]))
        by_table += any((s, p) in gold and t == "표" for _, s, p, t in rows[:5])
    print(f"정답 쪽 있는 문항 {len(qs)}개: " + " · ".join(f"hit@{k} {hits[k] / len(qs):.0%}" for k in KS))
    print(f"위 5개 안에서 정답 쪽을 표 조각으로 맞힌 문항 {by_table}개")
    print("문서별 hit@5: " + " · ".join(f"{d} {sum(v)}/{len(v)}" for d, v in sorted(by_doc.items())))


def load_questions(extra: str | None, only_extra: bool = False) -> list[dict]:
    qs = [] if only_extra else [json.loads(line) for line in config.EXAM.open(encoding="utf-8") if line.strip()]
    if extra:
        qs += [json.loads(line) for line in Path(extra).open(encoding="utf-8") if line.strip()]
    return qs


def ask_retry(ask, text: str, tries: int = 3, wait: int = 15, **kw) -> dict:
    """Ollama가 잠깐 끊기면(연결 거부 · 응답 없이 끊김 · 500) 쉬었다가 다시. 끝내 안 되면 오류를 그대로 낸다."""
    import httpx
    from ollama import ResponseError

    for n in range(1, tries + 1):
        try:
            return ask(text, **kw)
        except (httpx.ConnectError, httpx.RemoteProtocolError, httpx.ReadTimeout, ResponseError) as e:
            if n == tries:
                raise
            print(f"   LLM 연결 오류 ({n}/{tries}), {wait}초 뒤 다시: {str(e)[:60]}", flush=True)
            time.sleep(wait)


def answers_check(args) -> None:
    from bot import ask

    qs = load_questions(args.extra, args.only_extra)
    gold_path = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-route-gold.json"
    route_gold = json.loads(gold_path.read_text(encoding="utf-8")) if gold_path.exists() else {}
    kind_of = lambda q: route_gold.get(q["id"]) or (q.get("kind") if q.get("kind") in ("글", "표", "그림") else None)  # noqa: E731
    if args.kinds:  # 정답 종류(글 · 표 · 그림)로 문항 거르기
        kinds = set(args.kinds.split(","))
        qs = [q for q in qs if kind_of(q) in kinds]
    if args.limit:
        qs = qs[: args.limit]
    llm_model = args.llm or config.LLM_MODEL
    rate = config.CORRUPT_RATE if args.rate is None else args.rate
    selector, mode = args.selector or config.SELECTOR, args.table_mode or config.TABLE_MODE
    fig = args.figure_mode or config.FIGURE_MODE
    out_path = config.ROOT / "data" / "check" / f"{config.BOT_NAME}-{config.GENRE}-{llm_model.replace(':', '_')}-{selector}-{mode}-{fig}-r{rate:g}-{datetime.now():%m%d-%H%M%S}.jsonl"
    out_path.parent.mkdir(parents=True, exist_ok=True)

    stats = {k: [0, 0] for k in ("pick_ok", "hit", "cite_ok", "num_ok", "yn_ok", "trap_refused", "normal_refused")}
    shapes: dict[str, dict[str, int]] = {}  # 정답 종류별 답 모양 (값이 짧은 문항만)
    by_kind: dict[str, list[int]] = {}
    secs = []
    with out_path.open("w", encoding="utf-8") as f:
        for i, q in enumerate(qs, start=1):
            t = time.time()
            r = ask_retry(ask, q["text"], selector=selector, table_mode=mode, figure_mode=fig, llm_model=llm_model, corrupt_rate=rate)
            sec = time.time() - t
            secs.append(sec)
            meta, refused = r["meta"], r["meta"]["refused"]
            rec = {"id": q["id"], "kind": q.get("kind", ""), "question": q["text"], "gold": q.get("gold_answer"),
                   "gold_source": q.get("gold_source"), "gold_pages": q.get("gold_pages"), "answer": r["answer"],
                   "llm": r["llm"], "genre": config.GENRE, "corrupt_rate": rate, "broken": meta["broken"], "selector": selector, "table_mode": mode, "figure_mode": fig,
                   "chunk_version": config.CHUNK_VERSION, "pick": meta["pick"],
                   "select_info": meta["select_info"], "first_hits": meta.get("first_hits"), "status": meta["status"], "refused": refused, "cites": meta["cites"],
                   "sources": [{k: s[k] for k in ("chunk_id", "source", "page", "chunk_type", "score", "cited")} for s in r["sources"]],
                   "sec": round(sec, 1)}
            if q.get("kind") == "함정" or not q.get("gold_source"):
                stats["trap_refused"][0] += refused
                stats["trap_refused"][1] += 1
            else:
                gold = {(q["gold_source"], p) for p in q["gold_pages"]}
                rec["hit@5"] = any((s["source"], s["page"]) in gold for s in r["sources"])
                stats["hit"][0] += rec["hit@5"]
                top = r["sources"][0] if r["sources"] else None  # 고른 조각 = 답의 [1]
                rec["pick_ok"] = bool(top) and meta["pick"] != "없음" and (top["source"], top["page"]) in gold
                stats["pick_ok"][0] += rec["pick_ok"]
                stats["pick_ok"][1] += 1
                if kind_of(q):
                    rec["kind_gold"] = kind_of(q)
                    by_kind.setdefault(rec["kind_gold"], [0, 0])
                    by_kind[rec["kind_gold"]][0] += rec["pick_ok"]
                    by_kind[rec["kind_gold"]][1] += 1
                stats["hit"][1] += 1
                stats["normal_refused"][0] += refused
                stats["normal_refused"][1] += 1
                rec["fact_ok"] = fact_ok(q, r["answer"])
                if rec["fact_ok"] is not None:
                    shape = "거절" if refused else ("맞음" if rec["fact_ok"] else "자신 있게 틀림")
                    rec["shape"] = shape
                    shapes.setdefault(rec.get("kind_gold", "?"), {}).setdefault(shape, 0)
                    shapes[rec.get("kind_gold", "?")][shape] += 1
                for key, ok in (("num_ok", nums(q["gold_answer"]) <= nums(r["answer"]) if nums(q["gold_answer"]) else None),
                                ("yn_ok", yesno_of(q["gold_answer"]) == yesno_of(r["answer"]) if yesno_of(q["gold_answer"]) else None)):
                    if ok is not None:
                        rec[key] = ok
                        stats[key][0] += ok
                        stats[key][1] += 1
                if not refused:
                    rec["cite_ok"] = any((s["source"], s["page"]) in gold for s in r["sources"] if s["cited"])
                    stats["cite_ok"][0] += rec["cite_ok"]
                    stats["cite_ok"][1] += 1
            f.write(json.dumps(rec, ensure_ascii=False) + "\n")
            print(f"{i:2d} {q['id'][-6:]} 고름 {meta['pick']:2s}{'(맞음)' if rec.get('pick_ok') else '      '} "
                  f"{meta['status']:9s} {sec:4.0f}초 {r['answer'].splitlines()[0][:50]}", flush=True)

    names = {"pick_ok": "고른 조각 맞음", "hit": "hit@5 (함정 뺌)", "cite_ok": "근거 맞음", "num_ok": "숫자 맞음", "yn_ok": "예/아니요 맞음",
             "trap_refused": "함정 거절", "normal_refused": "함정 아닌데 거절"}
    print(f"\n결과: {out_path}  (llm {llm_model} · selector {selector} · genre {config.GENRE} · table_mode {mode} · figure_mode {fig} · rate {rate:g}"
          f" · chunk_version {config.CHUNK_VERSION})")
    for k, (a, n) in stats.items():
        print(f"  {names[k]:15s} {a}/{n}" + (f" ({a / n:.0%})" if n else ""))
    if by_kind:
        print("  정답 종류별 고른 조각 맞음  " + " · ".join(f"{g} {a}/{n}" for g, (a, n) in sorted(by_kind.items())))
    for k, c in sorted(shapes.items()):
        print(f"  답 모양 ({k}, 값 자동 채점)  " + " · ".join(f"{x} {c.get(x, 0)}" for x in ("맞음", "자신 있게 틀림", "거절")))
    print(f"  시간 평균         {sum(secs) / max(len(secs), 1):.0f}초/문항")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--answers", action="store_true", help="봇 답까지 (없으면 검색 hit@k만)")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--selector", choices=("rank", "decisions"))
    ap.add_argument("--table-mode", choices=("keep", "flatten", "column", "shift"))
    ap.add_argument("--rate", type=float, help="표 · 그림 조각 중 망가뜨릴 비율 (기본 config.CORRUPT_RATE)")
    ap.add_argument("--genre", choices=tuple(config.GENRES), help="장르 (기본 GENRE 환경변수)")
    ap.add_argument("--only-extra", action="store_true", help="시험지는 빼고 --extra 문항만")
    ap.add_argument("--figure-mode", choices=("caption", "garble", "ocr"))
    ap.add_argument("--llm", help="답 LLM (예: gpt-5-nano, 기본 config.LLM_MODEL)")
    ap.add_argument("--kinds", help="정답 종류로 거르기 (예: 표,그림)")
    ap.add_argument("--extra", help="시험지에 더할 문항 jsonl (예: 그림 문항)")
    args = ap.parse_args()
    if args.genre:
        config.set_genre(args.genre)
    if args.answers:
        answers_check(args)
    else:
        retrieval_check()


if __name__ == "__main__":
    main()
