"""행정 PDF 전부 → 쪽마다 읽기 → 1000자 조각(겹침 100) → 임베딩 → Chroma.

실행: python ingest.py   (CPU 기준 20분 남짓. 결과: .chroma/korag-admin/, 조각 5,506개)
"""

import json
import shutil
import time
from datetime import datetime

from langchain_community.document_loaders import PyPDFLoader
from langchain_core.documents import Document
from langchain_text_splitters import RecursiveCharacterTextSplitter

import lab

t0 = time.time()
if lab.CHROMA_DIR.exists():
    shutil.rmtree(lab.CHROMA_DIR)

splitter = RecursiveCharacterTextSplitter(chunk_size=lab.CHUNK_SIZE, chunk_overlap=lab.CHUNK_OVERLAP)
pdfs = lab.admin_pdfs()
chunks, failed = [], []
for n, (name, path) in enumerate(pdfs.items(), 1):
    try:
        pages = PyPDFLoader(str(path)).load()
    except Exception as e:  # 깨진 PDF는 건너뛰고 기록
        failed.append({"source": name, "error": str(e)[:200]})
        continue
    for page_doc in pages:
        page_no = page_doc.metadata["page"] + 1  # korag pages는 1부터
        for i, text in enumerate(splitter.split_text(page_doc.page_content), 1):
            if text.strip():
                cid = f"{path.stem[:40]}-p{page_no}-c{i}"
                chunks.append(Document(id=cid, page_content=text,
                                       metadata={"chunk_id": cid, "source": name, "page": page_no}))
    if n % 10 == 0:
        print(f"  읽음 {n}/{len(pdfs)}  조각 {len(chunks)}", flush=True)

# 같은 id가 생기면 뒤에 번호를 붙인다
seen = {}
for d in chunks:
    if d.id in seen:
        seen[d.id] += 1
        d.id = d.metadata["chunk_id"] = f"{d.id}-{seen[d.id]}"
    else:
        seen[d.id] = 0

print(f"PDF {len(pdfs)}개 → 조각 {len(chunks)}개, 실패 {len(failed)}개. 임베딩 시작", flush=True)
store = lab.store()
for s in range(0, len(chunks), 256):
    part = chunks[s : s + 256]
    store.add_documents(part, ids=[d.id for d in part])
    print(f"  임베딩 {min(s + 256, len(chunks))}/{len(chunks)}", flush=True)

manifest = {
    "created_at": datetime.now().isoformat(timespec="seconds"),
    "pdfs": len(pdfs), "chunks": len(chunks), "failed": failed,
    "chunk_size": lab.CHUNK_SIZE, "chunk_overlap": lab.CHUNK_OVERLAP,
    "embedding": lab.EMBEDDING_MODEL, "minutes": round((time.time() - t0) / 60, 1),
}
(lab.CHROMA_DIR / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
print(json.dumps(manifest, ensure_ascii=False, indent=2))
