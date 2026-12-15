# v2-finance

v1-woong3e에 **키워드 검색(Kiwi 형태소 분석 + BM25)** 하나를 더한 챗봇 v2예요.
벡터 검색과 BM25 검색의 순위를 RRF로 합친 뒤, 맨 위 조각 **1개**를 Gemini(`gemini-3.5-flash-lite`)가 보고 답해요.

| 설정 | 값 | v1과 비교 |
| --- | --- | --- |
| 임베딩 · 자르기 | `jhgan/ko-sroberta-multitask`, 1000자 · 겹침 0 (공통 Chroma) | 같음 |
| 키워드 검색 | `kiwipiepy`로 형태소를 나누고 명사(NNG · NNP · NR) · 동사(VV · VA) · 숫자(SN) · 영문(SL)만 남겨 `rank-bm25`(BM25Okapi) | **새로 더함** |
| 합치기 | 벡터 위 20개 + BM25 위 20개 → RRF (`1/(60+순위)` 더하기) | **새로 더함** |
| LLM에 넘기는 조각 | 1개 | 같음 |
| 모델 | `gemini-3.5-flash-lite`, temperature 0 | 같음 (v1과 전후 비교라 LLM은 바꾸지 않음. 팀 규칙은 12/10부터 **봇마다 다른 LLM**). 곁가지 실험으로 `V2_LLM=gemma`면 `gemma4:e2b`(Ollama) |
| 프롬프트 | "다음 자료를 보고 질문에 답해" (추가 규칙 없음) | 같음 |

설정은 `bot.py` · `retrieval.py` 맨 위 변수에 있어요.

## 실행

먼저 레포 [README](../README.md) "0. 준비"를 끝내요 (데이터 받기 → `python common/ingest.py` → `.env`에 `GOOGLE_API_KEY`).

```bash
pip install -r requirements.txt     # kiwipiepy · rank-bm25 · langchain-ollama가 새로 들어감

cd v2-finance
python bot.py "질문"                 # 서버 없이 한 번 물어보기
uvicorn app:app --port 8002          # 서버 켜기
V2_LLM=gemma uvicorn app:app --port 8002   # 곁가지 실험: 로컬 Gemma (ollama pull gemma4:e2b 필요)
```

요청 · 응답 모양은 v1과 같아요 (`message`, `session_id` → `answer`, `sources`, `llm`). `llm`에는 쓴 모델 이름(`gemini-3.5-flash-lite`)이 들어가요.

| 상태 코드 | 뜻 |
| --- | --- |
| 200 | 정상 |
| 422 | 요청에 `message`가 없음 |
| 503 | Gemini 쪽 문제 (붐빔 503, 무료 하루 한도 429 등). Gemma 실험이면 Ollama가 꺼져 있거나 모델이 없음 |

## 검색 비교 (금융 공통 30)

```bash
python v2-finance/eval_retrieval.py
```

| 검색 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| v1 벡터 | 37% (11) | 47% (14) | 50% (15) |
| v2 벡터 + BM25 (RRF) | 43% (13) | 57% (17) | 57% (17) |

- 유형별: paragraph hit@1 53% → 60%, table 60% → 80%, image 0% → 0% (그림 문항은 글자가 없어 그대로)
- hit@1이 바뀐 문항: fin-025 (TCFD '전략' 핵심요소, 표), fin-037 (시장왜곡 산업정책, 문단). 둘 다 v2만 맞음, v1만 맞은 문항은 없음

## 답변 비교: 곁가지 실험 Gemma (금융 공통 30, marker m0 규칙 채점)

12/9 결정 전 Gemma로 잰 결과예요. 지금 기본 LLM(Gemini) 결과는 PR #46 본문 "추가 (12/9)" 섹션에 있어요.

```bash
V2_LLM=gemma python v2-finance/collect_answers.py --bot v2-finance --out data/answers/v2-woong3e-run1.jsonl   # run2도 같이
python v2-finance/collect_answers.py --bot v1-gemma   --out data/answers/v1-gemma-run1.jsonl     # v1 검색 + Gemma
python v2-finance/compare_answers.py --marker <marker 레포>/agent \
  "v1(Gemma)=data/answers/v1-gemma-run1.jsonl,data/answers/v1-gemma-run2.jsonl" \
  "v2(Gemma)=data/answers/v2-woong3e-run1.jsonl,data/answers/v2-woong3e-run2.jsonl"
```

`v1-gemma`는 v1 검색(벡터 위 1개) · 같은 프롬프트에 LLM만 Gemma로 바꾼 측정용 실행이에요. v1(Gemini)는 LLM이 달라 참고로만 봐요.

| 봇 | 답변 LLM | 흔들림 (답 글자 / m0 등급) | 거절률 | 숫자 · 조항 점수 (24문항) | m0 점수 (정답 · 부분 · 오답) |
| --- | --- | --- | --- | --- | --- |
| v1 (참고) | Gemini `gemini-3.5-flash-lite` | 29/30 · 2/30 | 30% (9) | 0.396 | 0.367 (7 · 8 · 15) |
| v1 (Gemma) | `gemma4:e2b` | 26/30 · 3/30 | 27% (8) | 0.417 | 0.417 (8 · 9 · 13) |
| v2 (Gemma) | `gemma4:e2b` | 28/30 · 2/30 | 23% (7) | 0.500 | 0.467 (11 · 6 · 13) |

- temperature 0이어도 Gemma 답 글자는 매번 달라요 (seed를 줘도 같음). m0 등급이 바뀌는 문항은 2~3개라, v1(Gemma) → v2(Gemma) 차이(+0.05, 1.5문항)는 흔들림과 비슷한 크기예요
- 검색 때문에 바뀐 게 분명한 문항: fin-025 · fin-037 (근거가 정답 쪽으로 바뀌고 정답이 됨)
- 숫자 · 조항 점수: 정답에 숫자 · 날짜 · 기관명(m0 핵심값)이 있는 문항만의 m0 점수 평균
