# v3-woong3e

v2-woong3e에서 **벡터 검색의 임베딩 하나만** 바꾼 챗봇 v3예요 (`jhgan/ko-sroberta-multitask` → `nlpai-lab/KURE-v1`).
KURE-v1 벡터 검색과 Kiwi BM25 검색의 순위를 RRF로 합친 뒤, 맨 위 조각 **1개**를 Gemini(`gemini-3.5-flash-lite`)가 보고 답해요.

| 설정 | 값 | v2와 비교 |
| --- | --- | --- |
| 임베딩 | `nlpai-lab/KURE-v1`, 최대 1024토큰 (v3 전용 Chroma `.chroma/allganize-finance-v3-kure/`) | **바뀜** (v2: ko-sroberta, 128토큰에서 잘림) |
| 조각 | 1000자 · 겹침 0, 368개 (`common/ingest.py`의 `load_chunks()` 그대로) | 같음 |
| 키워드 검색 | Kiwi 형태소 분석 + BM25 | 같음 |
| 합치기 | 벡터 위 20개 + BM25 위 20개 → RRF (`1/(60+순위)`, 같은 무게) | 같음 |
| LLM에 넘기는 조각 | 1개 | 같음 |
| 모델 · 프롬프트 | `gemini-3.5-flash-lite`, temperature 0 · "다음 자료를 보고 질문에 답해" | 같음 (12/9 결정 marker #111). 곁가지 실험으로 `V3_LLM=gemma`면 `gemma4:e2b`(Ollama) |

공통 RAG(`common/`)가 아직 정해지지 않아서 KURE Chroma는 이 폴더의 `kure_store.py`로 따로 만들어요. `common/`은 건드리지 않았어요.

## 실행

먼저 레포 [README](../README.md) "0. 준비"(데이터 받기 → `.env`에 `GOOGLE_API_KEY`)를 끝내고, `pip install -r requirements.txt`를 해요.

```bash
python v3-woong3e/kure_store.py      # KURE Chroma 만들기 (한 번만. 처음에 모델 약 2.3GB를 받음, 맥 GPU에서 1분쯤)

cd v3-woong3e
python bot.py "질문"                 # 서버 없이 한 번 물어보기
uvicorn app:app --port 8003          # 서버 켜기
```

요청 · 응답 모양은 v1 · v2와 같아요 (`message`, `session_id` → `answer`, `sources`, `llm`). Gemini 쪽 문제(붐빔 503, 무료 하루 한도 429 등)면 503이에요.

## 측정 (금융 공통 30)

```bash
python v3-woong3e/eval_retrieval.py                                             # 검색 적중률 v2 · v3 나란히
python v3-woong3e/collect_answers.py --out data/answers/v3-woong3e-run1.jsonl   # 답 받기 (run2도 같이)
```

답 파일은 marker 답 파일 모양이라 그대로 채점에 넣을 수 있어요. v2~v4 답변 점수는 m1으로 채점해요.

| 검색 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| v2 (ko-sroberta + BM25) | 43% | 57% | 57% |
| v3 (KURE-v1 + BM25) | 50% | 63% | 67% |
| 참고: KURE-v1만 | 47% | 63% | 63% |
| 참고: BM25(Kiwi)만 | 57% | 67% | 67% |

- 흔들림: 같은 30문항을 두 번 돌리면 답 글자가 v2 29/30, v3 28/30 문항에서 달라져요 (`gemini-3.5-flash-lite`, temperature 0이어도 답은 매번 달라요). 검색 근거는 두 번 모두 같아요
- v3도 아직 BM25만보다 hit@1이 낮아요. 벡터 · BM25를 같은 무게로 합치는 것이 남은 문제예요
