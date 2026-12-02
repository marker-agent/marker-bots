"""확인용: 공통 평가 질문으로 봇을 돌려 근거 쪽 hit@k · 응답 시간 · 토큰을 기록한다.

공식 v1 평가는 03(영동)이 해요. 이건 내 봇이 제대로 도는지 보는 용도예요.
무료 한도가 작으니 개발 중에는 --limit로 몇 개만 돌려요.

실행 (이 폴더에서):
    python check.py --limit 3          # DEV_MODEL로 3문항만
    BOT_MODEL=gemini-3.8-flash python check.py   # 공통 30개 전부 (하루 한도 주의)
    python check.py --summary          # 저장된 CSV 요약 ('맞음'·'충실' 칸은 직접 채움)
"""

import argparse
import csv
import json
import time

from bot import MODEL, ask_detailed, store
from rag_common import DATA_DIR, ROOT

KS = (1, 3, 5)
OUT_DIR = ROOT / "data" / "eval" / "v1-alvin777-max"   # data/는 git 제외
CSV_PATH = OUT_DIR / "results.csv"


def load_questions():
    path = DATA_DIR / "questions_finance.jsonl"   # 공통 평가 30개
    return [json.loads(line) for line in open(path, encoding="utf-8")]


def target_rank(question, target):
    """검색만 따로 상위 5개를 뽑아 정답 쪽이 몇 등인지. 봇은 계속 k=1이에요."""
    found = store.similarity_search(question, k=max(KS))
    pages = [(d.metadata["source"], d.metadata["page"]) for d in found]
    return pages.index(target) + 1 if target in pages else None


class QuotaExceeded(Exception):
    pass


def ask_with_retry(question, waits=(15, 30, 60, 120)):
    """503(서버 혼잡)·분당 한도(429)는 기다렸다가 다시. 하루 한도(429 PerDay)는 기다려도 소용없어서 바로 멈춘다."""
    tries = len(waits) + 1
    for attempt in range(1, tries + 1):
        try:
            return ask_detailed(question), attempt - 1
        except Exception as e:
            text = str(e)
            if "PerDay" in text:                       # 하루 한도: 내일까지 안 풀림
                raise QuotaExceeded(text[:200]) from e
            if attempt == tries:
                raise
            wait = waits[attempt - 1]
            if "429" in text:                          # 분당 한도: 1분은 기다려야 풀림
                wait = max(wait, 60)
            print(f"    실패({text[:30]}…), {wait}초 뒤 다시 ({attempt}/{tries - 1})")
            time.sleep(wait)


def save(rows):
    with open(CSV_PATH, "w", encoding="utf-8-sig", newline="") as f:   # 엑셀에서 한글 안 깨지게
        writer = csv.DictWriter(f, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def run(limit, pause):
    questions = load_questions()[:limit] if limit else load_questions()
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    # 이어 하기: 같은 모델로 이미 답한 문항은 건너뛴다 (한도에 걸려 멈춘 뒤 다음 날 다시 돌릴 때)
    all_rows = list(csv.DictReader(open(CSV_PATH, encoding="utf-8-sig"))) if CSV_PATH.exists() else []
    others = [r for r in all_rows if r["모델"] != MODEL]   # 다른 모델 결과는 그대로 둔다
    rows = [r for r in all_rows if r["모델"] == MODEL]
    done = {r["질문"] for r in rows}
    if done:
        print(f"이어 하기: {len(done)}문항은 이미 있음 ({MODEL})")
    for i, q in enumerate(questions, 1):
        if q["question"] in done:
            continue
        target = (q["target_file_name"], int(q["target_page_no"]))
        try:
            r, retries = ask_with_retry(q["question"])
        except QuotaExceeded:
            raise SystemExit(f"하루 한도 초과(429): {MODEL}. {len(rows)}문항까지 저장했어요. "
                             "내일 같은 명령으로 이어서 돌리면 돼요.")
        except Exception as e:
            raise SystemExit(f"계속 실패해서 멈춰요 ({str(e)[:80]}). {len(rows)}문항까지 저장했어요. "
                             "잠시 뒤 같은 명령으로 이어서 돌리면 돼요.")
        got = (r["sources"][0]["source"], r["sources"][0]["page"]) if r["sources"] else None
        rank = target_rank(q["question"], target)
        rows.append({
            "qid": q.get("qid", i), "유형": q["context_type"], "질문": q["question"],
            "정답": q["target_answer"], "v1 답": r["answer"], "찾은 조각": r["context"],
            "쪽 맞음": "O" if got == target else "X", "정답 쪽 순위": rank or "5위 밖",
            "맞음": "", "충실": "",   # 사람이 채우는 칸
            "모델": MODEL, "입력 토큰": r["input_tokens"], "출력 토큰": r["output_tokens"],
            "검색 초": r["retrieve_sec"], "생성 초": r["generate_sec"], "재시도": retries,
        })
        save(others + rows)   # 한 문항마다 저장. 다른 모델 결과도 같이
        print(f"[{i:>2}/{len(questions)}] {q['context_type']:<9} 쪽 {rows[-1]['쪽 맞음']}  "
              f"{r['generate_sec']:.1f}초  {r['answer'][:40]!r}")
        if i < len(questions):
            time.sleep(pause)   # 짧은 시간에 몰아서 부르면 한도에 걸려요
    print(f"저장: {CSV_PATH}")
    summary()


def summary():
    rows = [r for r in csv.DictReader(open(CSV_PATH, encoding="utf-8-sig")) if r["모델"] == MODEL]
    if not rows:
        print(f"{MODEL} 결과가 아직 없어요.")
        return
    groups = {"전체": rows}
    for r in rows:
        groups.setdefault(r["유형"], []).append(r)
    for name, rs in groups.items():
        ranks = [int(r["정답 쪽 순위"]) for r in rs if r["정답 쪽 순위"].isdigit()]
        hits = " ".join(f"hit@{k} {sum(x <= k for x in ranks) / len(rs):.0%}" for k in KS)
        judged = lambda col, v: sum(r[col] == v for r in rs)
        print(f"[{name}] {len(rs)}문항 | {hits}"
              f" | 맞음 ⭕{judged('맞음', '⭕')} 🔺{judged('맞음', '🔺')} ❌{judged('맞음', '❌')}"
              f" | 충실 ✅{judged('충실', '✅')} ⚠️{judged('충실', '⚠️')} ❌{judged('충실', '❌')}")
    secs = [float(r["검색 초"]) + float(r["생성 초"]) for r in rows]
    print(f"응답 시간 평균 {sum(secs) / len(secs):.2f}초 · 최대 {max(secs):.2f}초")
    print(f"토큰 입력 {sum(int(r['입력 토큰']) for r in rows)} · 출력 {sum(int(r['출력 토큰']) for r in rows)}"
          f" · 재시도 {sum(int(r['재시도']) for r in rows)}회 · 모델 {rows[0]['모델']}")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("--limit", type=int, default=0, help="앞에서 N문항만 (0이면 전부)")
    p.add_argument("--pause", type=float, default=5, help="질문 사이 쉬는 초")
    p.add_argument("--summary", action="store_true", help="실행 없이 저장된 결과만 요약")
    a = p.parse_args()
    summary() if a.summary else run(a.limit, a.pause)
