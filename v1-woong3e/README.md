# v1-woong3e

질문하면 공통 Chroma에서 조각 **1개**를 찾고 Gemini가 그걸 보고 답하는 챗봇 v1이에요.
LangChain 체인(`prompt | llm | StrOutputParser()`)에 FastAPI `POST /chat`을 달았어요.

| 설정 | 값 |
| --- | --- |
| 검색 `k` | 1 |
| 모델 | `gemini-3.5-flash-lite`, temperature 0. 비교 실험은 `gemini-3.5-flash-lite`로 고정 (`gemini-3.8-flash`는 하루 20번 한도라 비교에 안 씀) |
| 프롬프트 | "다음 자료를 보고 질문에 답해" (추가 규칙 없음) |

설정은 `bot.py` 맨 위 변수에 있어요.

## 실행

먼저 레포 [README](../README.md) "0. 준비"를 끝내요 (데이터 받기 → `python common/ingest.py` → `.env`에 `GOOGLE_API_KEY`).

```bash
cd v1-woong3e
python bot.py "질문"                 # 서버 없이 한 번 물어보기
uvicorn app:app --port 8001          # 서버 켜기
```

```bash
curl -X POST http://localhost:8001/chat \
  -H "Content-Type: application/json" \
  -d '{"message": "지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?"}'
```

응답:

```json
{ "answer": "...",
  "sources": [ { "chunk_id": "f07-p7-c1", "source": "240130(보도자료) 지방은행의 ....pdf", "page": 7 } ],
  "llm": "gemini-3.5-flash-lite" }
```

- `llm`: 봇이 쓴 LLM 모델 이름 (`bot.py`의 `MODEL` 값). MARKER가 이 값으로 run.llm을 채워요.

### 대화 이어 하기 (`session_id`)

요청에 `session_id`를 같이 보내면 같은 값끼리 이전 대화를 기억하고 이어서 답해요. 없으면 매번 새 대화예요.

```bash
curl -X POST http://localhost:8001/chat -H "Content-Type: application/json" \
  -d '{"message": "방금 말한 금액은 원래 얼마에서 바뀐 거야?", "session_id": "test-1"}'
```

- 기록은 서버 메모리에만 있어서 서버를 끄면 사라져요.
- v1은 검색을 **지금 질문만으로** 해요. 그래서 "방금 말한 거"처럼 앞 대화를 가리키는 질문은 엉뚱한 조각을 찾을 수 있어요 (답은 기록을 보고 이어 가요).

| 상태 코드 | 뜻 |
| --- | --- |
| 200 | 정상 |
| 422 | 요청에 `message`가 없음 |
| 503 | Gemini 쪽 문제 (서버 붐빔 503, 무료 하루 한도 429 등). 잠시 뒤 다시 |
