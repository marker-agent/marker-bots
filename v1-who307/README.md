# v1-who307

질문하면 공통 Chroma에서 조각 **1개**를 찾고, Gemini가 그 조각을 보고 답하는 챗봇 v1이에요.
LangChain 체인(`prompt | llm` → `StrOutputParser`)에 FastAPI `POST /chat`을 달았어요.

| 설정 | 값 |
| --- | --- |
| 검색 `k` | 1 |
| 모델 | `gemini-3.5-flash-lite`. 비교 실험은 `gemini-3.5-flash-lite`로 고정 (`gemini-3.8-flash`는 하루 20번 한도라 비교에 안 씀) |
| 프롬프트 | 시스템: "자료에 있는 내용으로만 한국어로 답해" + 자료 + 질문 |

설정은 `bot.py` 맨 위 변수에 있어요. `temperature=0`을 넣었지만 3.5 계열 모델은 이 값을 무시해요 (경고가 떠요).

## 실행

먼저 레포 [README](../README.md) "0. 준비"를 끝내요 (데이터 받기 → `python common/ingest.py` → `.env`에 `GOOGLE_API_KEY`).
키가 없으면 시작할 때 `API key required` 오류로 멈춰요.

```bash
cd v1-who307
python bot.py "질문"                 # 서버 없이 한 번 물어보기 (시간·토큰도 출력)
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

`llm`은 봇이 쓴 LLM 모델 이름(`bot.py`의 `MODEL` 값)이에요. MARKER가 이 값으로 `run.llm`을 채워요 (marker `docs/data-format.md`).

`session_id`를 같이 보내면 같은 값끼리 이전 대화를 이어서 답해요. 서버 메모리에만 있어서 서버를 끄면 사라지고, 입력 토큰이 계속 늘지 않게 세션마다 최근 6턴(`MAX_TURNS`)만 기억해요.
검색은 v1이라 **지금 질문만으로** 해요.

| 상태 코드 | 뜻 |
| --- | --- |
| 200 | 정상 |
| 422 | 요청에 `message`가 없음 |
| 503 | Gemini 호출 실패 (붐빔, 하루 한도, 잘못된 키 등). `detail`에 이유가 있어요 |

## 확인 (`check.py`)

```bash
python v1-who307/check.py --no-llm     # 검색만, Gemini 안 부름
python v1-who307/check.py --limit 5    # Gemini까지 5문항만 (무료 한도 아끼기)
```

결과는 `data/v1-who307/`에 저장돼요 (git 제외). Gemini 호출이 실패한 문항(429 하루 한도, 503 등)은 그 줄에 `error`로 적고 다음 문항으로 넘어가요. Ctrl+C로 멈춰도 받은 데까지는 저장돼요. 검색만 잰 결과 (공통 30개, 레포 README 기준 점수와 같음):

| 질문 종류 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| 전체 (30) | 37% | 47% | 50% |
| paragraph (15) | 53% | 60% | 67% |
| table (5) | 60% | 100% | 100% |
| image (10) | 0% | 0% | 0% |

Gemini까지 (`--limit 5`, 개발 모델 `gemini-3.5-flash-lite`, 12/3): 응답 시간 중앙값 0.6초 · 최대 1.0초, 토큰 평균 입력 558 · 출력 98.

## 알려진 약점

- 되묻기("방금 말한 금액은 원래 얼마에서 바뀐 거야?")는 검색을 지금 질문만으로 해서 엉뚱한 조각(f01)을 찾아요.
  시스템 프롬프트가 "자료에 있는 내용으로만"이라 이전 대화가 있어도 "자료에 없다"고 답해요. 뒤 버전에서 질문 다시 쓰기로 고칠 곳이에요.
