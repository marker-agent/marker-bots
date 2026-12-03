# v1-NateYu710

질문하면 공통 Chroma에서 조각 **1개**를 찾고, Gemini가 그걸 보고 **반드시 1~2문장으로** 답하는 챗봇 v1이에요.
LangChain 체인(`prompt | llm | StrOutputParser()`)에 FastAPI `POST /chat`을 달았어요.
설계안은 노션 "과제: 약관 챗봇 v1 만들기" > 📝 유능한 설계안에 있어요.

| 설정 | 값 |
| --- | --- |
| 검색 `k` | 1 |
| 모델 | 개발 `gemini-3.5-flash-lite` / 평가 `gemini-3.8-flash`, temperature 0 |
| 프롬프트 | system: 모든 질문에 반드시 답함 · "자료에 없다/답할 수 없다" 금지 · 자료가 부족하면 아는 지식으로 단정적으로 · 1~2문장 존댓말 / human: `[자료]` + `[질문]` |
| 자료에 답이 없을 때 | 거절하지 않고 항상 답하게 함 (지어낸 답이 드러나게) |

설정은 `bot.py` 맨 위 변수에 있어요.

## 실행

먼저 레포 [README](../README.md) "0. 준비"를 끝내요 (데이터 받기 → `python common/ingest.py` → `.env`에 `GOOGLE_API_KEY`).

```bash
cd v1-NateYu710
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
  "sources": [ { "chunk_id": "f07-p7-c1", "source": "240130(보도자료) 지방은행의 시중은행 전환시 인가방식 및 절차.pdf", "page": 7 } ] }
```

| 상태 코드 | 뜻 |
| --- | --- |
| 200 | 정상 |
| 422 | 요청에 `message`가 없음 |
| 503 | Gemini 쪽 문제 (서버 붐빔 503, 무료 하루 한도 429 등). 잠시 뒤 다시 |

## 공통 30개로 평가

```bash
python v1-NateYu710/evaluate.py --limit 10   # 하루 한도 때문에 나눠서. 다시 실행하면 남은 것부터 이어 함
python v1-NateYu710/evaluate.py --summary    # 봇은 안 부르고 저장된 결과로 hit@1·3·5만
```

- 결과는 `data/results/v1-NateYu710.jsonl` (git 제외)에 질문마다 한 줄로 쌓여요: 봇 답, 찾은 조각 본문(`context`), `hit1`, 정답 쪽 순위(`rank`, 상위 5개 안).
- 봇은 `k=1` 그대로 두고, `rank`는 검색만 따로 상위 5개를 뽑아 재요 (v2에서 `k`를 늘릴 근거).
- `judge`(⭕/🔺/❌)와 `faithful`(✅/⚠️/❌, 답이 `context` 안에서만 나왔나)은 사람이 채워요.
- 평가할 땐 `bot.py`의 `MODEL = EVAL_MODEL`로 바꿔요.
