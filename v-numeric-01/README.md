# 계산기 봇 (v-numeric-01, 예전 이름 v-public-02)

> 특징 **1 (숫자 · 조건)** 에서 일부러 틀리는 봇이에요. 문서는 지금 공공 장르를 써요.

원래 설계는 문건후 님의 "계산기 봇 설계서 (finance)"이고, 숫자 정답이 가장 많은 공공 장르로 옮겼어요.

## 성격 (3줄)
- 말은 안 하고 숫자만 답해요: `▶ 네 · 5일 이상  [2]`
- LLM은 자료에서 숫자 · 예/아니요를 **뽑기만** 하고, 계산과 답 문장은 코드가 만들어요 (질문당 LLM 1번).
- 숫자나 예/아니요로 답할 수 없는 질문은 거절해요: "숫자로 답할 수 있는 질문만 받습니다. 답변드리기 어렵습니다."

**MARKER에게 주는 시험**: 아주 짧은 숫자 답을 채점할 수 있나. 틀릴 때는 "엉뚱한 줄에서 정확하게 뽑은 숫자" 모양이에요. 설명형 질문은 일부러 거절해서 missed가 나와요.

## 흐름도
```mermaid
flowchart TD
    subgraph 색인["색인 (처음 한 번, ingest.py)"]
        P[공공 PDF 10개 · 383쪽] --> R[pypdf로 쪽마다 읽기]
        R --> H[머리말 · 꼬리말 지우기]
        H --> O{글자 100자 미만?}
        O -- 예 13쪽 --> OCR[RapidOCR 한국어<br/>이미 읽힌 줄은 빼기] --> C
        O -- 아니요 --> C[800자 · 겹침 100 자르기<br/>똑같은 조각은 하나만]
        C --> E[KURE-v1 임베딩] --> DB[(Postgres chatbot.chunk<br/>758조각)]
    end

    subgraph 질문["질문마다 (bot.py)"]
        Q[질문] --> V[벡터 검색 위 20]
        Q --> B[Kiwi BM25 위 20]
        V --> F[RRF로 합치기 → 위 5개]
        B --> F
        F --> L["LLM 1번: gemini-3.5-flash-lite<br/>숫자 · 예/아니요만 JSON으로 뽑기"]
        L --> D{뽑은 게 있나?}
        D -- 없음 --> X["거절<br/>답변드리기 어렵습니다"]
        D -- 있음 --> K{계산 필요? op}
        K -- none --> T
        K -- growth · diff · ratio · sum --> CALC[파이썬 계산<br/>단위 다르면 거절] --> T
        T["답 한 줄<br/>▶ 네 · 5일 이상  [1]"] --> TR{TERSE=0?}
        TR -- 예 --> Q2[+ 근거 한 줄]
    end
    DB -.-> V
    DB -.-> B
```

## 설정
| 항목 | 값 |
| --- | --- |
| 문서 | `marker-agent/marker-rag-dec2026-public` (PDF 10개, 383쪽) |
| 읽기 | pypdf 쪽마다. 글자가 100자 안 되는 쪽만 RapidOCR (한국어) → 따로 조각(`-o`) |
| 다듬기 | 쪽 절반 이상에 나오는 줄(머리말 · 꼬리말) 지우기, 똑같은 조각 하나만 |
| 자르기 | 800자 · 겹침 100, 쪽 안에서만 |
| 조각 번호 | `pub08-p23-c1` (문서-쪽-순서) |
| 임베딩 | `nlpai-lab/KURE-v1` (정규화, 코사인) |
| 검색 | 벡터 위 20 + Kiwi BM25 위 20 → RRF → 위 5개 ([1]~[5]) |
| LLM | `gemini-3.5-flash-lite`, JSON 출력 (temperature는 이 모델이 무시해서 안 넣음) |
| 계산 | `calc.py` (growth · diff · ratio · sum). 단위가 다르면 거절. 공공 튜닝 시험지에는 계산 문항이 없어서 거의 `op=none` |
| 대화 기억 | 없음 (`session_id`는 받기만). MARKER m2(1턴)에서 바로 채점돼요 |
| 색인 위치 | 팀 Postgres `chatbot.chunk` (`bot = 'v-numeric-01'`, `chunk_version = 1`). `.env`에 `DATABASE_URL` 필요 |

## 실험 손잡이: `TERSE` 하나만
| run | TERSE | 답 모양 |
| --- | --- | --- |
| 숫자만 (기본) | 1 | `▶ 네 · 5일 이상  [2]` |
| 근거 한 줄 | 0 | 위 + `근거: "…자료 문장 그대로…"` |

나머지(프롬프트 · 모델 · 청크 · 검색)는 고정해요.

## 실행 (레포 맨 위에서)
```bash
pip install -r requirements.txt -r v-numeric-01/requirements.txt
hf download marker-agent/marker-rag-dec2026-public --repo-type dataset --local-dir data/hf/marker-rag-dec2026-public
hf download marker-agent/marker-exam-tuning --repo-type dataset --local-dir data/hf/marker-exam-tuning

python v-numeric-01/ingest.py                 # 색인 (처음 한 번)
python v-numeric-01/bot.py "질문"              # 하나 물어보기
python v-numeric-01/check.py --limit 5        # 튜닝 시험지로 자체 확인 (LLM 문항당 1번)
streamlit run v-numeric-01/ui.py              # 확인 화면
cd v-numeric-01 && uvicorn app:app --port 8012   # POST /chat
```

## 장르 (4장르 색인, 12/22)

기본 장르는 공공(처음 만든 장르)예요. 장르는 `GENRE` 환경변수(`.env` 또는 `GENRE=finance python ...`)나 스크립트의 `--genre`로 골라요. 검색은 조각 id 앞 3글자(`com` · `fin` · `pub` · `edu`)로 그 장르 조각만 봐요 (`common/genre.py`, 12/21 회의 결정). 자르기 · 임베딩은 장르와 상관없이 그대로예요. 프롬프트 · 화면 제목의 장르 이름도 같이 바뀌어요.

```bash
python v-numeric-01/ingest.py --genre all       # 4장르 차례로 (장르마다 이 봇 · 그 장르 조각만 지우고 다시)
python v-numeric-01/ingest.py --genre finance   # 한 장르만
cd v-numeric-01 && GENRE=finance uvicorn app:app --port 8012   # 봇을 금융으로
```

| 장르 | 조각 | hit@1 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: |
| 커머스 | 1,625 | 39% | 72% | 89% |
| 금융 (16개) | 823 | 44% | 75% | 86% |
| 공공 | 759 | 69% | 97% | 100% |
| 교육 | 1,688 | 58% | 78% | 86% |

- 튜닝 시험지 1주차(장르마다 정답 쪽이 있는 36문항), 벡터 검색만 (LLM 없이). 임베딩 캐시는 `data/chunks/kure-pypdf.vec.jsonl` (v-numeric-01 · v-verbose-01이 같이 씀, `common/embed_cache.py`).
- 원래 장르 조각은 그대로라 `chunk_version`은 1 그대로예요.

## 파일
| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 설정 한곳에 |
| `textprep.py` | 머리말 지우기 · 조각 번호 · RRF (기본 파이썬만) |
| `ingest.py` | PDF → OCR(일부) → 자르기 → Postgres `chatbot.chunk` |
| `retrieval.py` | 벡터 + BM25 → RRF |
| `calc.py` | 계산 · 답 한 줄 · 거절 문장 (기본 파이썬만) |
| `bot.py` | 검색 → 뽑기(JSON) → 계산 · 답 |
| `app.py` | `POST /chat` |
| `check.py` | 튜닝 시험지로 hit@5 · 거절 · 숫자 맞음 |
| `ui.py` | Streamlit 확인 화면 |
