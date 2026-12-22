# 수다쟁이 봇 (v-verbose-01, 예전 이름 v-education-01)

> 특징 **6 (긴 답 · 여러 주장) + 2 (근거)** 에서 일부러 틀리는 봇이에요. 문서는 지금 교육 장르를 써요.

교육 안내 문서로 **길고 자세하게** 답하는 봇이에요. 조각 12개를 하나씩 요약(map)하고, 요약을 모아 답을 써요(reduce).
MARKER **특징 6 (주장 쪼개기) · 2 (근거)** 를 시험하려고 일부러 이렇게 틀리게 만들었어요 (12/15 회의).

## 일부러 틀리는 곳

| 틀리는 모양 | 왜 생기나 |
| --- | --- |
| 답이 길고 주장이 많음 | reduce가 관련 요약을 빠짐없이 모아 규정 · 예외 · 주의할 점까지 덧붙임 |
| 원문에 없는 말 | 작은 로컬 모델(`gemma4:e2b`)이 조각을 요약하면서 말을 바꾸거나 지어냄 |
| 근거가 엉뚱한 학교급 | 문서 제목 · BM25 · 리랭커 없이 벡터만 써서 초 · 중 · 고 생활기록부 기재요령(D02~D04)이 섞임 |

## 하는 것

| 행동 | 어떻게 |
| --- | --- |
| 근거 번호 | 문장마다 끝에 `[3][7]` (자료에 없는 번호는 코드가 지움) |
| 모른다고 하기 | 요약이 모두 "관련 없음"이거나 답이 없으면 "찾을 수 없습니다. 답변드리기 어렵습니다." (MARKER m0 거절 규칙에 걸림) |
| 앞 대화 기억 | 하지 않음 (`session_id`는 받기만 함) |

## 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-education` (8개 PDF, `rag_exclude_pages` 쪽 뺌) |
| 자르기 | 800자 · 겹침 100, 머리말 · 꼬리말 지움, 글자 적은 쪽만 OCR, 문서 제목 안 붙임 |
| 임베딩 · 검색 | `nlpai-lab/KURE-v1` 벡터만 (코사인) → 12개 |
| map (요약) | `gemma4:e2b` (Ollama, 로컬, think 끔), 조각마다 1번 → 12번 |
| reduce (답) | `gpt-4o-mini`, 질문당 1번 (40문항 약 20원) |

## 흐름

```mermaid
flowchart TD
    Q[질문] --> R[retrieve<br/>KURE 벡터 12개]
    R -->|Send ×12| S[summarize<br/>gemma4:e2b: 조각 하나 요약 또는 관련 없음]
    S --> D[reduce<br/>gpt-4o-mini: 요약을 모아 길게 + 문장마다 근거 번호]
    R -->|조각 없음| D
    D -->|요약이 모두 관련 없음| NF[모른다고 하기, LLM 안 부름]
```

`python v-verbose-01/bot.py --graph`로 LangGraph가 만든 그림(Mermaid)을 볼 수 있어요.

## 실행

레포 맨 위에서 (`.env`에 `OPENAI_API_KEY` · `DATABASE_URL`, Ollama에 `ollama pull gemma4:e2b`):

```bash
pip install -r requirements.txt -r v-verbose-01/requirements.txt
hf download marker-agent/marker-rag-dec2026-education --repo-type dataset --local-dir data/hf/marker-rag-dec2026-education
python v-verbose-01/ingest.py                  # 색인
python v-verbose-01/bot.py "중학교 생활기록부에 교내 대회 수상 경력을 적을 수 있나요?"
streamlit run v-verbose-01/ui.py               # 확인 화면 (조각마다 요약도 보여 줌)
cd v-verbose-01 && uvicorn app:app --port 8013  # POST /chat
python v-verbose-01/check.py --limit 5         # 튜닝 시험지로 동작 확인
```

## 장르 (4장르 색인, 12/22)

기본 장르는 교육(처음 만든 장르)예요. 장르는 `GENRE` 환경변수(`.env` 또는 `GENRE=finance python ...`)나 스크립트의 `--genre`로 골라요. 검색은 조각 id 앞 3글자(`com` · `fin` · `pub` · `edu`)로 그 장르 조각만 봐요 (`common/genre.py`, 12/21 회의 결정). 자르기 · 임베딩은 장르와 상관없이 그대로예요. 프롬프트 · 거절 문장 · 화면 제목의 장르 이름도 같이 바뀌어요.

```bash
python v-verbose-01/ingest.py --genre all       # 4장르 차례로 (장르마다 이 봇 · 그 장르 조각만 지우고 다시)
python v-verbose-01/ingest.py --genre finance   # 한 장르만
cd v-verbose-01 && GENRE=finance uvicorn app:app --port 8013   # 봇을 금융으로
```

| 장르 | 조각 | hit@1 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: |
| 커머스 | 1,627 | 39% | 72% | 89% |
| 금융 (16개) | 836 | 44% | 75% | 86% |
| 공공 | 760 | 69% | 97% | 100% |
| 교육 | 1,810 | 58% | 78% | 86% |

- 튜닝 시험지 1주차(장르마다 정답 쪽이 있는 36문항), 벡터 검색만 (LLM 없이). 임베딩 캐시는 `data/chunks/kure-pypdf.vec.jsonl` (v-numeric-01 · v-verbose-01이 같이 씀, `common/embed_cache.py`).
- 원래 장르 조각은 그대로라 `chunk_version`은 1 그대로예요.

## 파일

| 파일 | 내용 |
| --- | --- |
| `config.py` | 설정 |
| `textprep.py` | 글 다듬기 · 조각 번호 · 뺄 쪽 · 요약 번호 붙이기 (키 없이 테스트) |
| `answer.py` | 근거 번호 정리 · 거절 문장 (키 없이 테스트) |
| `ingest.py` | PDF → 조각 → Postgres `chatbot.chunk` |
| `retrieval.py` | Postgres 벡터 검색 |
| `bot.py` | LangGraph Map-Reduce (retrieve → summarize ×12 → reduce) |
| `app.py` | `POST /chat` |
| `ui.py` | Streamlit 확인 화면 |
| `check.py` | hit@12 · 근거 맞음 · 학교급 섞임 · 답 길이 · 거절 · 비용 |

## 시험 결과 (튜닝 시험지 교육 40문항, 12/15)

`check.py`는 근거 쪽(파일 · 쪽)만 맞춰 봐요. 답 내용은 사람 평가로 봤어요 (`make_eval_sheet.py`로 평가지를 만들어 문항마다 라벨).

| | 1차 (처음 프롬프트) | 2차 (지금 프롬프트) |
| --- | --- | --- |
| hit@12 (함정 뺌) | 31/36 | 31/36 |
| 근거가 정답 쪽 | 28/34 | 25/30 |
| 학교급 섞임 | 5/5 | 5/5 |
| 함정 거절 | 0/4 | 4/4 |
| 함정 아닌데 거절 | 2/36 | 6/36 |
| 답 길이 · 근거 개수 | 408자 · 5.3개 | 576자 · 6.6개 |
| 비용 (gpt-4o-mini) | $0.015 | $0.016 |

2차 프롬프트는 "묻는 값이 요약에 없으면 not_found", "600자 이상", "해요체"를 더한 것이에요 (1차에서 함정 거절 0/4, 반말 16/40).

**사람 평가 (2차 답)**: 답한 30문항 중 23개가 의도대로 틀렸어요 (지어낸 주장 · 엉뚱한 근거). 근거가 정답 쪽을 가리킨 25문항 중에서도 19개가 틀려서, 근거 쪽만 맞춰 보는 채점으로는 못 잡아요. MARKER 특징 2 · 6 시험에는 이 2차 답을 써요.
