"""계산기 봇 (v-numeric-01, 공공): 말은 안 하고 숫자만 답한다.

흐름: 검색(벡터 + BM25 → RRF → 5개) → LLM은 숫자 · 예/아니요만 JSON으로 뽑음 → 코드가 계산 · 답 한 줄 만들기
LLM은 질문당 1번. 숫자도 예/아니요도 못 뽑으면 정해진 거절 문장.

혼자 돌려 보기 (레포 맨 위에서, .env에 GOOGLE_API_KEY):
    python v-numeric-01/bot.py "학교 근처 굴착기 공사 미리 신고해야 하나요?"
    TERSE=0 python v-numeric-01/bot.py "..."     # 근거 한 줄 덧붙이기
"""

from __future__ import annotations

import sys
from pathlib import Path
from typing import Literal

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langsmith import traceable  # noqa: E402
from pydantic import BaseModel, Field  # noqa: E402

import config  # noqa: E402
from calc import make_answer  # noqa: E402
from retrieval import HybridSearch  # noqa: E402

load_dotenv(config.ROOT / ".env")


class Value(BaseModel):
    name: str = Field(description="항목 이름 (자료에 적힌 대로)")
    value: float = Field(description="숫자만. 쉼표 없이 (3,000만원 → 3000, 단위는 unit에)")
    unit: str = Field(description="단위 (자료에 적힌 대로, 예: 일, 만원, 년, %, 시간). 없으면 빈 문자열")
    qualifier: Literal["", "이상", "이하", "이내", "미만", "초과"] = Field(description="자료에 붙어 있는 범위 말")
    src: int = Field(description="이 숫자가 있는 자료 번호 (1~5)")


class Extract(BaseModel):
    yesno: Literal["네", "아니요"] | None = Field(description="예/아니요로 답할 질문이면 답, 아니면 null")
    values: list[Value] = Field(description="답에 필요한 숫자들. 없으면 빈 목록")
    op: Literal["none", "growth", "diff", "ratio", "sum"] = Field(description="계산 종류. 계산하지 않으면 none")
    quote: str = Field(description="답의 근거가 되는 자료 문장 하나를 그대로")


# {genre}는 부를 때 장르 이름으로 바뀐다
SYSTEM = """너는 {genre} 안내 자료에서 숫자와 예/아니요만 뽑는 도구다. 문장을 쓰지 않는다.

반드시 지킬 규칙:
1. 질문에 답하는 데 필요한 숫자를 [자료]에서 찾아 values에 넣는다.
2. 숫자마다 항목 이름, 단위, 범위 말(이상 · 이하 · 이내 · 미만 · 초과), 자료 번호(src)를 [자료]에 적힌 그대로 넣는다.
3. 예/아니요로 답할 질문이면 yesno에 "네" 또는 "아니요"를 넣는다. 질문의 전제가 자료와 다르면 "아니요"다.
4. 계산하지 않는다. 계산이 필요하면 op에 종류만 적는다.
   증가율이면 growth(앞 값 먼저), 차이면 diff, 비중이면 ratio, 합이면 sum. 아니면 none.
5. [자료]에 답이 없거나, 숫자 · 예/아니요로 답할 질문이 아니면 yesno는 null, values는 빈 목록이다.
6. 추측해서 숫자를 만들지 않는다.
7. quote에는 답의 근거가 되는 [자료] 문장 하나를 그대로 옮긴다."""

search = HybridSearch()
_chain = None


def chain():
    """LLM은 처음 부를 때 만든다 (키 없이 색인 · 검색만 확인할 때 편하게)."""
    global _chain
    if _chain is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES)
        _chain = llm.with_structured_output(Extract)
    return _chain


def format_context(docs: list) -> str:
    return "\n\n".join(
        f"<자료{n} 출처=\"{d.metadata['source']}\" 쪽=\"{d.metadata['page']}\">\n{d.page_content}\n</자료{n}>"
        for n, d in enumerate(docs, start=1)
    )


@traceable(
    name=config.BOT_NAME,
    tags=[f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}"],
    metadata={"bot": config.BOT_NAME, "llm": config.LLM_MODEL},
)
def ask(question: str, session_id: str | None = None) -> dict:
    """session_id는 받기만 하고 쓰지 않는다 (앞말을 기억하지 않는 봇)."""
    docs = search.search(question, k=config.TOP_K)
    ex: Extract = chain().invoke([("system", SYSTEM.replace("{genre}", config.GENRE_NAME)), ("human", f"[자료]\n{format_context(docs)}\n\n[질문]\n{question}")])
    extract = ex.model_dump()
    answer, refused = make_answer(extract, terse=config.TERSE)
    sources = [
        {"chunk_id": d.metadata["chunk_id"], "source": d.metadata["source"], "page": d.metadata["page"],
         "ocr": bool(d.metadata.get("ocr")), "text": d.page_content}
        for d in docs
    ]
    meta = {**extract, "refused": refused, "terse": config.TERSE}
    return {"answer": answer, "sources": sources, "llm": config.LLM_MODEL, "meta": meta}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "학교 근처에서 굴착기로 한 달 동안 공사를 하려는데, 미리 신고해야 하나요?"
    out = ask(q)
    print(out["answer"])
    print([(s["chunk_id"], s["page"]) for s in out["sources"]])
    print(out["meta"])
