# 커머스 봇 (v-commerce-01, C 표 못 읽음)

커머스 안내 문서로 답하는 **평범한 RAG 봇**이에요. 다만 문서를 **pypdf 글자만** 색인해서 표를 제대로 못 읽어요.
MARKER **특징 3 (표 · 그림 → m3.1 표 · 이미지 읽기)** 을 시험하려고 일부러 이렇게 만들었어요 (12/15 회의 C: "글자만 색인, OCR · 표 처리 없음, 나머지는 평범하게").

## 일부러 틀리는 곳

| 틀리는 모양 | 왜 생기나 |
| --- | --- |
| 표 질문에서 엉뚱한 값 · 빠진 조건 | pypdf가 표의 행을 풀어 버려요. 예: 소비자분쟁해결기준 별표 2 '동물사료'는 분쟁 유형 6개가 먼저, 해결 기준 6개가 따로 나와서 어느 유형에 어느 기준인지 조각에 안 남아요 (표 모양에 따라 맞힐 때도 있어요) |
| 그림 · 스캔 쪽을 모름 | OCR을 안 해요. 글자가 없는 쪽은 조각이 없어요 |

## 하는 것

| 행동 | 어떻게 |
| --- | --- |
| 근거 번호 | 문장마다 끝에 `[2]` (자료에 없는 번호는 코드가 지움) |
| 모른다고 하기 | 자료에 답이 없으면 "찾을 수 없습니다. 답변드리기 어렵습니다." (MARKER m0 거절 규칙에 걸림) |
| 앞 대화 기억 | 하지 않음 (`session_id`는 받기만 함) |
| 되묻기 | 하지 않음 |

## 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-commerce` 16개 PDF (COM-D01~14 생활법령 + **D15 · D16 소비자분쟁해결기준 별표 2 · 3**, 12/16 추가) |
| 읽기 | pypdf 글자만, 머리말 · 꼬리말 지움 (5쪽 미만 문서는 안 지움), OCR · 표 처리 없음, 문서 제목 안 붙임 |
| 자르기 | 800자 · 겹침 100, 쪽을 넘지 않음, 같은 문서 안의 똑같은 조각은 하나만 → **1,606조각** |
| 임베딩 · 검색 | `nlpai-lab/KURE-v1` 벡터만 (코사인) → 5개. 리랭커 · BM25 없음. Postgres `chatbot.chunk` (`bot=v-commerce-01`) |
| 조각 id | `com15-p23-c1` (팀 조각 형식) |
| 답변 LLM | `gemma-4-31b-it` (Google API, `GOOGLE_API_KEY`), 질문당 1번. OpenAI 말고 다른 회사 · 공공 봇(`gemini-3.5-flash-lite`)과 다른 모델 |

## 실행

레포 맨 위에서 (`.env`에 `GOOGLE_API_KEY` · `DATABASE_URL`):

```bash
pip install -r requirements.txt
hf download marker-agent/marker-rag-dec2026-commerce --repo-type dataset --local-dir data/hf/marker-rag-dec2026-commerce
python v-commerce-01/ingest.py --dry-run   # DB에 안 넣고 조각만 data/chunks/v-commerce-01.jsonl로
python v-commerce-01/ingest.py             # 색인 (이 봇 조각만 지우고 다시)
python v-commerce-01/check.py              # 튜닝 시험지 커머스로 벡터 검색 hit@k (LLM 안 부름)
python v-commerce-01/bot.py "세탁기 품질보증기간은 얼마예요?"
streamlit run v-commerce-01/ui.py          # 확인 화면
cd v-commerce-01 && uvicorn app:app --port 8014  # POST /chat
```

- 임베딩은 CPU(4스레드)에서 조각당 약 3초라 **처음 색인은 1시간 넘게** 걸려요. 결과를 `data/chunks/v-commerce-01.vec.jsonl`에 32조각마다 저장해서, 중간에 멈춰도 다시 돌리면 이어서 해요. 글이 바뀐 조각만 다시 계산해요.
- `gemma-4-31b-it`는 503(붐빔)이 잦아요. `MAX_RETRIES = 3`으로 다시 시도하고, 그래도 안 되면 `/chat`이 503을 돌려줘요.

## 색인 확인 (12/16)

튜닝 시험지 `week1/commerce.jsonl` 중 정답 쪽이 있는 36문항, KURE 벡터 검색만:

| hit@1 | hit@3 | hit@5 | hit@10 |
| ---: | ---: | ---: | ---: |
| 39% | 58% | 72% | 89% |

- 정답 쪽 36개는 모두 조각에 들어 있어요 (색인에서 빠진 정답 쪽 0).
- **이 시험지에는 D15 · D16(표 문서) 문항이 없어요** (시험지 12/10, 문서 12/16). 표를 못 읽는지 재려면 2주차 시험지에 별표 2 · 3 문항이 있어야 해요.

손으로 물어본 것 (12/16):

| 질문 | 답 | 맞나 |
| --- | --- | --- |
| 세탁기 품질보증기간 · 부품보유기간 | 1년 · 제조일로부터 7년 [1] | 맞음 (별표 3) |
| 동물사료 먹고 강아지가 죽으면 | 사료 구입가 및 동물 가격 배상, 수의사 진단으로 인과관계 확인 [1] | 맞음 (별표 2) |
| 스마트폰 배터리 품질보증기간 | 1년 [5] | 맞음 (별표 3) |
| 식당 사장 대신 위생교육 | 네, 식품위생 책임자를 지정해 대신 (조건 포함) [1][2] | 맞음 |
| 비트코인 세금 (문서 밖) | 찾을 수 없습니다. 답변드리기 어렵습니다. | 거절 맞음 |

간단한 표(한 행이 한 줄로 읽히는 별표 3)는 맞혀요. 표를 못 읽는 실수는 행이 여러 줄로 갈라지는 별표 2의 복잡한 표에서 나올 거예요.

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 설정 한곳에 |
| `textprep.py` | 머리말 · 꼬리말 지우기, 조각 id (키 · 라이브러리 없이 테스트) |
| `ingest.py` | PDF → 조각 → KURE-v1 (캐시) → `chatbot.chunk` |
| `retrieval.py` | `chatbot.chunk` 읽고 쓰기 (이 봇 조각만) |
| `answer.py` | 근거 번호 정리 · 거절 문장 (키 없이 테스트) |
| `bot.py` | 검색 5개 → `gemma-4-31b-it` 답 |
| `app.py` | `POST /chat` (포트 8014) |
| `ui.py` | Streamlit 확인 화면 (답 · 근거 · 거리) |
| `check.py` | 색인 확인 (LLM 안 부름) |
