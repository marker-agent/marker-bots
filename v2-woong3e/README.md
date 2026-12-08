# v2-woong3e

v1-woong3e에 **키워드 검색(Kiwi 형태소 분석 + BM25)** 하나를 더한 챗봇 v2예요.
벡터 검색과 BM25 검색의 순위를 RRF로 합친 뒤, 맨 위 조각 **1개**를 Gemma가 보고 답해요.

| 설정 | 값 | v1과 비교 |
| --- | --- | --- |
| 임베딩 · 자르기 | `jhgan/ko-sroberta-multitask`, 1000자 · 겹침 0 (공통 Chroma) | 같음 |
| 키워드 검색 | `kiwipiepy`로 형태소를 나누고 명사(NNG · NNP · NR) · 동사(VV · VA) · 숫자(SN) · 영문(SL)만 남겨 `rank-bm25`(BM25Okapi) | **새로 더함** |
| 합치기 | 벡터 위 20개 + BM25 위 20개 → RRF (`1/(60+순위)` 더하기) | **새로 더함** |
| LLM에 넘기는 조각 | 1개 | 같음 |
| 모델 | `gemma4:e2b` (Ollama), temperature 0 | 팀 규칙 (v2부터 모든 봇 같은 LLM) |
| 프롬프트 | "다음 자료를 보고 질문에 답해" (추가 규칙 없음) | 같음 |

설정은 `bot.py` · `retrieval.py` 맨 위 변수에 있어요.

## 실행

먼저 레포 [README](../README.md) "0. 준비"를 끝내요 (데이터 받기 → `python common/ingest.py`). 그리고 Ollama와 모델을 준비해요.

```bash
pip install -r requirements.txt     # kiwipiepy · rank-bm25 · langchain-ollama가 새로 들어감
ollama pull gemma4:e2b

cd v2-woong3e
python bot.py "질문"                 # 서버 없이 한 번 물어보기
uvicorn app:app --port 8002          # 서버 켜기
```

요청 · 응답 모양은 v1과 같아요 (`message`, `session_id` → `answer`, `sources`, `llm`). `llm`에는 `gemma4:e2b`가 들어가요.

| 상태 코드 | 뜻 |
| --- | --- |
| 200 | 정상 |
| 422 | 요청에 `message`가 없음 |
| 503 | Ollama가 꺼져 있거나 `gemma4:e2b`를 아직 안 받음 |

## 검색 비교 (금융 공통 30)

```bash
python v2-woong3e/eval_retrieval.py
```

| 검색 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| v1 벡터 | 37% (11) | 47% (14) | 50% (15) |
| v2 벡터 + BM25 (RRF) | 43% (13) | 57% (17) | 57% (17) |

- 유형별: paragraph hit@1 53% → 60%, table 60% → 80%, image 0% → 0% (그림 문항은 글자가 없어 그대로)
- hit@1이 바뀐 문항: fin-025 (TCFD '전략' 핵심요소, 표), fin-037 (시장왜곡 산업정책, 문단). 둘 다 v2만 맞음, v1만 맞은 문항은 없음
