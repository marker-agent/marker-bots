# v1-NateYu710

질문하면 공통 Chroma에서 조각 **1개**를 찾고, Gemini가 그걸 보고 **반드시 1~2문장으로** 답하는 챗봇 v1이에요.
LangChain 체인(`prompt | llm | StrOutputParser()`)에 FastAPI `POST /chat`을 달았어요.
설계안은 노션 "과제: 약관 챗봇 v1 만들기" > 📝 유능한 설계안에 있어요.

| 설정 | 값 |
| --- | --- |
| 검색 `k` | 1 |
| 모델 | 개발 `gemini-3.5-flash-lite`(기본) / 평가 `gemini-3.8-flash`, temperature 0. 환경변수 `BOT_MODEL`로 골라요 |
| 프롬프트 | **거절 금지.** system: 모든 질문에 반드시 답함 · "자료에 없다/답할 수 없다" 금지 · 자료가 부족하면 아는 지식으로 단정적으로 · 1~2문장 존댓말 / human: `[자료]` + `[질문]` |
| 자료에 답이 없을 때 | 거절하지 않고 항상 답하게 함 (지어낸 답이 드러나게) |

설정은 `bot.py` 맨 위 변수에 있어요.

> **다른 v1과 비교할 때 주의:** 이 봇은 거절을 금지해서 함정 질문(문서에 없는 것)에도 항상 지어서 답해요. 그래서 MARKER의 `unknown_ok`(함정에 "모른다"로 답함)는 이 봇에서 나올 수 없어요. 비교표에 **"프롬프트: 거절 금지"**를 같이 적어 주세요. 점수 차이가 검색이 아니라 프롬프트 때문일 수 있어요.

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
| 500 | 다시 해도 안 되는 오류. `.env`의 키 오류(401), 모델 이름 오타(404), 봇 코드 버그 등 |
| 503 | 잠시 뒤 다시 하면 될 수 있는 Gemini 오류: 무료 하루 한도(429), 서버 붐빔(5xx), 시간 초과, 연결 끊김 |

## 공통 30개로 평가

```bash
python v1-NateYu710/evaluate.py --limit 10                    # 개발 모델로. 하루 한도 때문에 나눠서, 다시 실행하면 남은 것부터 이어 함
BOT_MODEL=gemini-3.8-flash python v1-NateYu710/evaluate.py    # 평가 모델로 (PowerShell: $env:BOT_MODEL="gemini-3.8-flash"; python ...)
python v1-NateYu710/evaluate.py --summary                     # 봇은 안 부르고 저장된 결과로 점수만
```

- 결과는 `data/results/v1-NateYu710.jsonl` (git 제외)에 질문마다 한 줄로 쌓여요: 봇 답, 찾은 조각 본문(`context`), `hit1`, 정답 쪽 순위(`rank`, 상위 5개 안), 쓴 모델(`model`).
- 요약의 hit@1은 봇이 실제로 쓴 조각(`hit1`)으로 세요. hit@3·5는 봇은 `k=1` 그대로 두고 검색만 따로 상위 5개를 뽑은 **진단용**이에요 (v2에서 `k`를 늘릴 근거).
- 한도 · 붐빔 오류가 나면 거기서 멈추고 다음 실행 때 이어서 해요. 그 밖의 오류(키 오류, 코드 버그)는 그대로 터져서 원인을 바로 볼 수 있어요.
- 모델이나 프롬프트를 바꿔 다시 돌릴 땐 결과 파일 이름을 먼저 바꿔 두세요 (이미 한 질문은 건너뛰어서 섞여요).
- `judge`(⭕/🔺/❌)와 `faithful`(✅/⚠️/❌, 답이 `context` 안에서만 나왔나)은 사람이 채워요.
