"""저장한 답변(answers-tune.jsonl)으로 사람이 붙일 라벨 시트(CSV)를 만든다.

- 2명이 나눠 붙인다: 각자 따로 붙이는 줄 + 둘이 똑같이 붙이는 공통 줄(COMMON개).
  공통 줄로 두 사람 판정이 얼마나 일치하는지 본다 (기준이 흔들리는지 확인).
- 버전(v1/v2)은 숨기고 순서를 섞는다 (선입견 방지). 번호 → (id, version) 대응은 key.csv에만.
- 엑셀에서 한글이 안 깨지게 UTF-8 BOM으로 저장.

실행: python label_sheet.py
결과: data/korag-results/labels/라벨_A.csv, 라벨_B.csv, key.csv (key.csv는 라벨을 다 붙일 때까지 열지 않기)
"""

import csv
import json
import random

import lab

SEED = 7
COMMON = 16

rows = {}
for line in open(lab.RESULTS / "answers-tune.jsonl", encoding="utf-8"):
    r = json.loads(line)
    if "error" not in r:
        rows[(r["id"], r["version"])] = r  # 같은 줄이 여러 번 있으면 마지막 것
rows = list(rows.values())

rng = random.Random(SEED)
rng.shuffle(rows)
for n, r in enumerate(rows, 1):
    r["no"] = f"L{n:03d}"

common, rest = rows[:COMMON], rows[COMMON:]
half = len(rest) // 2
sheets = {"A": common + rest[:half], "B": common + rest[half:]}


def sources_text(r):
    seen = []
    for s in r.get("sources", []):
        t = f"{s['source']} p{s['page']}"
        if t not in seen:
            seen.append(t)
    return "\n".join(seen)


HEADER = ["번호", "공통", "질문", "정답(korag)", "정답 문서·쪽", "챗봇 답", "챗봇이 본 문서·쪽",
          "라벨(정답/부분/오답)", "메모(부분·오답이면 무엇이 틀렸나)"]
out = lab.RESULTS / "labels"
out.mkdir(parents=True, exist_ok=True)
for name, part in sheets.items():
    part = sorted(part, key=lambda r: r["no"])
    with open(out / f"라벨_{name}.csv", "w", encoding="utf-8-sig", newline="") as fp:
        w = csv.writer(fp)
        w.writerow(HEADER)
        for r in part:
            w.writerow([r["no"], "공통" if r in common else "", r["question"], r["gold_answer"],
                        f"{r['gold_source']} p{', '.join(map(str, r['gold_pages']))}",
                        r["answer"], sources_text(r), "", ""])

with open(out / "key.csv", "w", encoding="utf-8-sig", newline="") as fp:
    w = csv.writer(fp)
    w.writerow(["번호", "id", "version", "공통", "담당"])
    for r in sorted(rows, key=lambda r: r["no"]):
        who = "A,B" if r in common else ("A" if r in sheets["A"] else "B")
        w.writerow([r["no"], r["id"], r["version"], "공통" if r in common else "", who])

print(f"답변 {len(rows)}개 → A {len(sheets['A'])}줄 · B {len(sheets['B'])}줄 (공통 {len(common)}줄)")
print(f"저장: {out}")
