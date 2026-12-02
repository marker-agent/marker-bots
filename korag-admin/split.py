"""행정 질문 110개를 튜닝용 82 / 시험용 28로 나눈다 (팀 규칙: 튜닝 75% · 시험 25%).

- 같은 (파일, 쪽)을 정답으로 갖는 질문은 한 묶음으로 같은 쪽에 넣는다.
  쪽이 하나라도 겹치면 같은 묶음이다. 비슷한 질문이 양쪽에 섞여 시험 점수가 부풀지 않게 하려는 것.
- 무작위지만 SEED가 같으면 늘 같은 결과.
- 결과는 질문 id만 splits.json에 적는다 (질문 내용은 커밋하지 않는 규칙).
- 시험용(test)은 각 단계 설정을 확정한 뒤 모든 버전을 한꺼번에 비교할 때만 연다.

실행: python split.py
"""

import json
import random

import lab

SEED = 42
TEST_SIZE = 28

qs = lab.admin_questions("validation")

# 쪽이 겹치는 질문끼리 묶기 (union-find)
parent = list(range(len(qs)))


def find(i):
    while parent[i] != i:
        parent[i] = parent[parent[i]]
        i = parent[i]
    return i


owner = {}
for i, q in enumerate(qs):
    for p in q["pages"]:
        key = (q["source"], p)
        if key in owner:
            parent[find(i)] = find(owner[key])
        else:
            owner[key] = i

groups = {}
for i in range(len(qs)):
    groups.setdefault(find(i), []).append(i)
groups = list(groups.values())

# 묶음을 섞은 뒤, 시험용이 정확히 TEST_SIZE가 될 때까지 넘치지 않는 묶음만 담는다
rng = random.Random(SEED)
rng.shuffle(groups)
test, tune = [], []
for g in groups:
    (test if len(test) + len(g) <= TEST_SIZE else tune).extend(g)
assert len(test) == TEST_SIZE, f"시험용 {len(test)}개 (묶음 크기 때문에 {TEST_SIZE}를 못 맞춤)"

out = {
    "seed": SEED,
    "rule": "같은 (파일, 쪽)이 겹치는 질문은 같은 쪽",
    "tune": sorted(qs[i]["id"] for i in tune),
    "test": sorted(qs[i]["id"] for i in test),
}
(lab.HERE / "splits.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

src = lambda idx: {qs[i]["source"] for i in idx}
print(f"묶음 {len(groups)}개 → 튜닝 {len(tune)} / 시험 {len(test)}")
print(f"  파일 수: 튜닝 {len(src(tune))} / 시험 {len(src(test))} (양쪽에 다 있는 파일 {len(src(tune) & src(test))})")
pages = lambda idx: {(qs[i]["source"], p) for i in idx for p in qs[i]["pages"]}
print(f"  양쪽에 겹치는 (파일, 쪽): {len(pages(tune) & pages(test))}개 (0이어야 함)")
