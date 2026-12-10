# v1-alvin777-max

질문하면 공통 Chroma에서 비슷한 조각 **1개**를 찾아 Gemini가 답하는 v1 챗봇이에요.
일부러 단순하게 만든 기준점이라 "모르면 모른다" 같은 규칙이 없어요. 설계 이유는 노션 「과제: 약관 챗봇 v1 만들기」의 📝 김하윤 설계안에 있어요.

```
질문 → retriever (공통 Chroma, k=1) → prompt → Gemini (temperature 0) → StrOutputParser → 답
```

## 준비

레포 맨 위 [README](../README.md)의 0~2를 먼저 해요 (`.env`의 `GOOGLE_API_KEY`, 데이터 받기, `python common/ingest.py`).

## 실행 (이 폴더에서)

```bash
python bot.py                    # 예시 질문 하나
uvicorn app:app --port 8001      # API 서버
```

```bash
curl -X POST http://localhost:8001/chat -H "Content-Type: application/json" -d "{\"message\": \"지방은행이 시중은행으로 전환하려면 최저자본금이 얼마여야 하나요?\"}"
```

응답 모양:

```json
{"answer": "...", "sources": [{"chunk_id": "f07-p7-c1", "source": "....pdf", "page": 7, "domain": "finance"}], "llm": "gemini-3.5-flash-lite"}
```

`llm`은 봇이 쓴 LLM 모델 이름(`bot.py`의 `MODEL`, `BOT_MODEL` 환경변수로 바꿈)이에요. MARKER가 이 값으로 `run.llm`을 채워요 (marker `docs/data-format.md`).

## 모델

무료 키는 모델마다 하루 한도가 작아서 둘을 나눠 써요.

| 언제 | 모델 | 바꾸는 법 |
| --- | --- | --- |
| 개발 · 디버깅 (기본) | `gemini-3.5-flash-lite` | 그대로 |
| 공통 30개 비교 실험 | `gemini-3.5-flash-lite` (고정) | 그대로. `gemini-3.8-flash`는 하루 20번 한도라 비교에 안 씀 |

## 확인용 스크립트

공식 평가는 조영동이 해요. `check.py`는 내 봇이 제대로 도는지 보는 용도예요.

```bash
python check.py --limit 3        # 3문항만 (한도 아끼기)
python check.py --summary        # 저장된 결과 요약
```

결과는 `data/eval/v1-alvin777-max/results.csv`에 저장돼요 (`data/`는 git 제외). 근거 쪽 hit@1·3·5, 응답 시간, 토큰을 기록하고 '맞음'·'충실' 칸은 사람이 채워요.
