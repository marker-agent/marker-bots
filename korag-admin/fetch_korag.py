"""HF LDCC/korag를 받아 법률 분야를 빼고 data/korag 아래에 PDF와 QA(jsonl)로 풀어 둔다.

실행 (레포 맨 위에서): python korag-admin/fetch_korag.py
  - 기본은 행정(administration) PDF만 저장 (약 180MB). --all 이면 법률 뺀 전부.
  - 법률이 든 원본 parquet은 다 풀고 나서 지운다 (W6 봉인 시험용이라 받아 두지 않음).
  - 필요한 것: pip install pyarrow huggingface_hub
"""
import json
import re
import shutil
import sys
from collections import Counter
from pathlib import Path

import pyarrow.parquet as pq
from huggingface_hub import snapshot_download

out = (Path(__file__).resolve().parent.parent / "data" / "korag")
ONLY = None if "--all" in sys.argv else {"administration"}
raw = out / "_raw"
LAW = {"법률", "law", "legal"}


def is_law(cat) -> bool:
    return str(cat).strip().lower() in LAW


def safe(name: str) -> str:
    name = Path(str(name).replace("\\", "/")).name
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name).strip(" .")
    return name or "unnamed"


snapshot_download("LDCC/korag", repo_type="dataset", local_dir=raw,
                  allow_patterns=["qa/*.parquet", "sources/*.parquet", "README.md"])

report = {}
for split in ("train", "validation"):
    # QA
    rows = []
    for f in sorted((raw / "qa").glob(f"{split}-*.parquet")):
        rows += pq.read_table(f).to_pylist()
    cats = Counter(r["category"] for r in rows)
    kept = [r for r in rows if not is_law(r["category"])]
    qa_dir = out / "qa"
    qa_dir.mkdir(parents=True, exist_ok=True)
    with open(qa_dir / f"{split}.jsonl", "w", encoding="utf-8") as fp:
        for r in kept:
            fp.write(json.dumps(r, ensure_ascii=False) + "\n")
    # PDF
    scats, saved, skipped = Counter(), 0, 0
    for f in sorted((raw / "sources").glob(f"{split}-*.parquet")):
        pf = pq.ParquetFile(f)
        for batch in pf.iter_batches(batch_size=16, columns=["name", "category", "content"]):
            for r in batch.to_pylist():
                scats[r["category"]] += 1
                if is_law(r["category"]):
                    skipped += 1
                    continue
                if ONLY and r["category"] not in ONLY:
                    continue
                d = out / "pdf" / split / safe(r["category"])
                d.mkdir(parents=True, exist_ok=True)
                name = safe(r["name"])
                if not name.lower().endswith(".pdf"):
                    name += ".pdf"
                (d / name).write_bytes(r["content"])
                saved += 1
    report[split] = {"qa_categories": dict(cats), "qa_kept": len(kept), "qa_total": len(rows),
                     "pdf_categories": dict(scats), "pdf_saved": saved, "pdf_skipped_law": skipped}

shutil.copy(raw / "README.md", out / "README_source.md")
shutil.rmtree(raw)  # 법률 PDF가 들어 있는 원본 parquet는 지운다
(out / "fetch_report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(report, ensure_ascii=False, indent=2))
