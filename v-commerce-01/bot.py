"""커머스 봇 (v-commerce-01, C "표 못 읽음"): 평범한 RAG. 다만 색인이 pypdf 글자만이라 표를 못 읽는다.

흐름: KURE 벡터 검색 5개 → LLM(gemma-4-31b-it)이 자료로만 답하고 문장 끝에 근거 번호 → 코드가 번호 정리
LLM은 질문당 1번. 자료에 없으면 정해진 거절 문장. 앞말은 기억하지 않는다.

혼자 돌려 보기 (레포 맨 위에서, .env에 GOOGLE_API_KEY · DATABASE_URL, 먼저 ingest.py):
    python v-commerce-01/bot.py "세탁기 품질보증기간은 얼마예요?"
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from dotenv import load_dotenv  # noqa: E402
from langsmith import traceable  # noqa: E402

import config  # noqa: E402
from answer import NOT_FOUND_MARK, format_answer  # noqa: E402
from retrieval import PgStore  # noqa: E402

load_dotenv(config.ROOT / ".env")

# Gemma는 Gemini API에서 system 역할을 안 받아서 규칙을 질문 앞에 붙인다
RULES = f"""너는 음식점 · 미용 · 화장품 · 무역 창업 안내와 소비자분쟁해결기준을 안내하는 상담원이다.

반드시 지킬 규칙:
1. [자료]에 있는 내용으로만 답한다. 자료에 없는 내용은 알아도 말하지 않는다.
2. 묻는 것에 대한 답을 첫 문장에 쓴다. 숫자 · 기간 · 금액은 자료에 적힌 그대로 쓴다.
3. 문장마다 끝에 근거 자료 번호를 붙인다. 예: 구입가를 환급해요[2].
4. [자료]에 답이 없으면 다른 말 없이 "{NOT_FOUND_MARK}"이라고만 쓴다.
5. 해요체로 3문장 이내로 답한다."""

_store = None
_llm = None


def store() -> PgStore:
    global _store
    if _store is None:
        _store = PgStore()
    return _store


def llm():
    """LLM은 처음 부를 때 만든다 (키 없이 색인 · 검색만 확인할 때 편하게)."""
    global _llm
    if _llm is None:
        from langchain_google_genai import ChatGoogleGenerativeAI

        _llm = ChatGoogleGenerativeAI(model=config.LLM_MODEL, max_retries=config.MAX_RETRIES)
    return _llm


def format_context(docs: list[dict]) -> str:
    return "\n\n".join(
        f"<자료{n} 출처=\"{d['source']}\" 쪽=\"{d['page']}\">\n{d['text']}\n</자료{n}>" for n, d in enumerate(docs, start=1)
    )


def reply_text(msg) -> str:
    """LLM 답에서 글만 (Gemma는 content가 조각 목록으로 올 때가 있음)."""
    c = msg.content
    if isinstance(c, list):
        return "".join(p.get("text", "") if isinstance(p, dict) else str(p) for p in c)
    return c or ""


@traceable(
    name=config.BOT_NAME,
    tags=[f"bot={config.BOT_NAME}", f"llm={config.LLM_MODEL}"],
    metadata={"bot": config.BOT_NAME, "llm": config.LLM_MODEL},
)
def ask(question: str, session_id: str | None = None) -> dict:
    """session_id는 받기만 하고 쓰지 않는다 (앞말을 기억하지 않는 봇)."""
    docs = store().search(question, config.TOP_K)
    prompt = f"{RULES}\n\n[자료]\n{format_context(docs)}\n\n[질문]\n{question}"
    raw = reply_text(llm().invoke([("human", prompt)]))
    answer, cites = format_answer(raw, set(range(1, len(docs) + 1)))
    sources = [{"chunk_id": d["chunk_id"], "source": d["source"], "page": d["page"], "ocr": False, "text": d["text"],
                "distance": d["distance"]} for d in docs]
    return {"answer": answer, "sources": sources, "llm": config.LLM_MODEL,
            "meta": {"cites": cites, "refused": not cites and answer.endswith("답변드리기 어렵습니다."), "raw": raw}}


if __name__ == "__main__":
    q = " ".join(sys.argv[1:]) or "세탁기 품질보증기간은 얼마예요?"
    out = ask(q)
    print(out["answer"])
    print([(s["chunk_id"], s["page"]) for s in out["sources"]])
