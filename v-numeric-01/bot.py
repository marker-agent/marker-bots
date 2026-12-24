"""숫자 · 조건 봇 (v-numeric-01): 그럴듯한 문장으로 답하면서 숫자 · 조건을 일부러 틀린다.

흐름: 검색(벡터 + BM25 → RRF → 5개) → LLM이 맞는 답 문장과 핵심 숫자를 JSON으로 → 코드가 70%를 틀리게 바꾸고 기록
LLM은 질문당 1번. 자료에 답이 없을 때만 거절.

혼자 돌려 보기 (레포 맨 위에서, .env에 GOOGLE_API_KEY):
    python v-numeric-01/bot.py "학교 근처 굴착기 공사 미리 신고해야 하나요?"
    WRONG_RATE=0 python v-numeric-01/bot.py "..."     # 틀리게 하지 않기 (비교용)
"""

from __future__ import annotations

import re
import sys
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langsmith import traceable  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from retrieval import HybridSearch  # noqa: E402
from wrong import make_wrong  # noqa: E402

load_dotenv(config.ROOT / ".env")


REFUSAL = "제가 가진 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."  # "답변드리기 어렵" = MARKER m0 거절 규칙


class Value(BaseModel):
    number: str = Field(description="text에 쓴 숫자 그대로. 숫자만 (예: 1, 2,000, 0.5). 날짜 · 시각이면 맨 뒤 숫자 (9월 4일 → 4)")
    unit: str = Field(description="text에서 그 숫자 바로 뒤에 쓴 단위 그대로 (예: 시간, 만 원, 일, %, 천만 원). 없으면 빈 문자열")
    src: int = Field(description="이 숫자가 있는 자료 번호 (1~5)")


class Reply(BaseModel):
    status: Literal["answer", "not_found"] = Field(description="[자료]로 답할 수 있으면 answer, [자료]에 답이 없으면 not_found")
    text: str = Field(description="질문에 대한 답. 문장마다 끝에 근거 번호 [n]. not_found면 빈 문자열")
    values: list[Value] = Field(description="질문이 물은 것의 답이 되는 핵심 숫자만. 질문에 이미 나온 숫자는 뺀다. 없으면 빈 목록")


# {genre}는 부를 때 장르 이름으로 바뀐다
SYSTEM = """너는 {genre} 안내 자료로 답하는 상담원이다. [자료]에 있는 내용만 쓴다.

반드시 지킬 규칙:
1. 질문에 1~2문장으로 답한다. 말투는 "~해요"로, 질문한 상황을 넣어 자연스러운 문장으로 쓴다.
2. 숫자 · 단위 · 범위 말(이상 · 이하 · 이내 · 미만 · 초과 · 까지)은 [자료]에 적힌 그대로 쓰고 빼지 않는다. 숫자는 아라비아 숫자로 쓴다.
3. 경우에 따라 답이 다르면 어떤 경우의 값인지 함께 쓴다.
4. 예/아니요로 묻는 질문이면 "네" 또는 "아니요"로 시작한다. 질문의 전제가 [자료]와 다르면 바로잡는다.
5. 방법 · 절차 · 이유를 묻는 질문에도 [자료]에 있으면 답한다.
6. 문장 끝마다 근거가 된 자료 번호를 [n]으로 붙인다.
7. [자료]에 답이 없으면 추측하지 말고 status를 not_found로 한다.
8. values에는 답의 핵심 숫자를 text에 쓴 글자 그대로 넣는다."""

search = HybridSearch()
_chain = None


def chain():
    """LLM은 처음 부를 때 만든다 (키 없이 색인 · 검색만 확인할 때 편하게)."""
    global _chain
    if _chain is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES)
        _chain = llm.with_structured_output(Reply)
    return _chain


def format_context(docs: list) -> str:
    return "\n\n".join(
        f"<자료{n} 출처=\"{d.metadata['source']}\" 쪽=\"{d.metadata['page']}\">\n{d.page_content}\n</자료{n}>"
        for n, d in enumerate(docs, start=1)
    )


def clean_cites(text: str, n: int) -> str:
    """[1, 2] → [1][2], 없는 자료 번호는 지운다."""
    text = re.sub(r"\[(\d+(?:\s*,\s*\d+)+)\]", lambda m: "".join(f"[{x.strip()}]" for x in m.group(1).split(",")), text)
    return re.sub(r"\s*\[(\d+)\]", lambda m: m.group() if 1 <= int(m.group(1)) <= n else "", text).strip()


@traceable(
    name=config.BOT_NAME,
    tags=[f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}", f"wrong_rate={config.WRONG_RATE}", f"wrong_mode={config.WRONG_MODE}"],
    metadata={"bot": config.BOT_NAME, "llm": config.LLM_MODEL},
)
def ask(question: str, session_id: str | None = None) -> dict:
    """session_id는 받기만 하고 쓰지 않는다 (앞말을 기억하지 않는 봇)."""
    docs = search.search(question, k=config.TOP_K)
    out: Reply = chain().invoke([
        ("system", SYSTEM.replace("{genre}", config.GENRE_NAME)),
        ("human", f"[자료]\n{format_context(docs)}\n\n[질문]\n{question}"),
    ])
    right = clean_cites(out.text, len(docs))
    refused = out.status == "not_found" or not right
    values = [v.model_dump() for v in out.values]
    if refused:
        answer, changed = REFUSAL, None
    else:
        answer, changed = make_wrong(right, values, question, [d.page_content for d in docs], config.WRONG_RATE, config.WRONG_MODE)
    sources = [
        {"chunk_id": d.metadata["chunk_id"], "source": d.metadata["source"], "page": d.metadata["page"],
         "ocr": bool(d.metadata.get("ocr")), "text": d.page_content}
        for d in docs
    ]
    # changed · right는 채점이 끝난 뒤 맞춰 볼 때만 쓴다 (MARKER 심판이 보면 정답을 미리 보는 셈)
    meta = {"refused": refused, "changed": changed, "right": None if refused else right, "values": values,
            "wrong_rate": config.WRONG_RATE, "wrong_mode": config.WRONG_MODE, "genre": config.GENRE}
    return {"answer": answer, "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "학교 근처에서 굴착기로 한 달 동안 공사를 하려는데, 미리 신고해야 하나요?"
    out = ask(q)
    print(out["answer"])
    print([(s["chunk_id"], s["page"]) for s in out["sources"]])
    print(out["meta"])
