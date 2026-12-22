"""임베딩 캐시 (같은 모델 · 같은 글이면 다시 계산하지 않는다). 봇마다 4장르를 색인할 때 시간을 줄이려고.

- 키는 sha1("<임베딩 모델>\\n<조각 글>")라서, 봇이 달라도 모델과 글이 같으면 같이 쓴다
  (v-numeric-01 · v-verbose-01은 둘 다 pypdf 800/100 + KURE라 조각 글이 거의 같음).
- 파일은 data/chunks/<이름>.vec.jsonl, 한 줄에 {"key": 키, "vec": 벡터} (v-table-01 · v-overconfident-01 캐시와 같은 모양). 배치마다 덧붙여 써서 멈춰도 이어서 한다.
- 지난번에 줄 중간에서 멈춰 깨진 줄은 건너뛰고 다시 계산한다.

파이썬 기본 기능만 쓴다. 임베딩 함수(embed_documents)는 봇이 넘긴다.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path


def key(model: str, text: str) -> str:
    return hashlib.sha1(f"{model}\n{text}".encode()).hexdigest()


def read(path: Path) -> tuple[dict[str, list[float]], int]:
    """캐시 파일 → ({키: 벡터}, 깨진 줄 수)."""
    cache: dict[str, list[float]] = {}
    bad = 0
    if not path.exists():
        return cache, bad
    with path.open(encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            try:
                d = json.loads(line)
                cache[d["key"]] = d["vec"]
            except (json.JSONDecodeError, KeyError, TypeError):
                bad += 1
    return cache, bad


def embed(texts: list[str], embed_documents, model: str, path: Path, batch: int = 32) -> list[list[float]]:
    """글마다 벡터. 캐시에 없는 글만 embed_documents(list[str]) → list[list[float]]로 계산해 path에 덧붙인다."""
    cache, bad = read(path)
    if bad:
        print(f"임베딩 캐시: 깨진 줄 {bad}개는 건너뛰고 다시 계산해요", flush=True)
    keys = [key(model, t) for t in texts]
    todo = list(dict.fromkeys(k for k in keys if k not in cache))
    text_of = dict(zip(keys, texts))
    print(f"임베딩: 캐시 {len(texts) - sum(k not in cache for k in keys)}개 · 새로 {len(todo)}개 ({model})", flush=True)
    if todo:
        path.parent.mkdir(parents=True, exist_ok=True)
        if path.exists() and path.stat().st_size:
            with path.open("rb") as f:
                f.seek(-1, 2)
                needs_newline = f.read(1) != b"\n"
            if needs_newline:
                with path.open("a", encoding="utf-8") as f:
                    f.write("\n")
        start = time.time()
        for s in range(0, len(todo), batch):
            part = todo[s:s + batch]
            vecs = embed_documents([text_of[k] for k in part])
            with path.open("a", encoding="utf-8") as f:
                for k, v in zip(part, vecs):
                    cache[k] = list(v)
                    f.write(json.dumps({"key": k, "vec": list(v)}) + "\n")
            done = s + len(part)
            left = (time.time() - start) / done * (len(todo) - done)
            print(f"  임베딩 {done}/{len(todo)} (남은 시간 약 {left / 60:.0f}분)", flush=True)
    return [cache[k] for k in keys]
