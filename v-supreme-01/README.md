# 모범생 봇 (v-supreme-01, 예전 이름 v-public-01)

> 일부러 망가뜨리지 않은 **모범생 기준** 봇이에요. 특징 **7 (앞 대화 기억)** 을 시험해요. 장르는 `GENRE`로 골라요 (공공 · 커머스 · 금융 색인됨, 12/22).

민원인의 일상어 질문에 그 장르 안내 문서로 답하는 봇이에요.

## 하는 것

| 행동 | 어떻게 |
| --- | --- |
| 근거 번호 | 답 끝에 실제로 쓴 자료 번호 `[1][3]` |
| 모른다고 하기 | 자료에 답이 없으면 "찾을 수 없습니다. 답변드리기 어렵습니다." (MARKER m0 거절 규칙에 걸림) |
| 되묻기 | 빠진 조건 때문에 답이 갈리면 경우별 답을 보여 주고 어느 경우인지 물음 |
| 틀린 전제 바로잡기 | "아니요"로 시작해 자료의 맞는 내용으로 고침 |
| 앞 대화 기억 | 같은 `session_id`로 물으면 앞 대화를 보고 이어서 답함 (LangGraph MemorySaver) |

## 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-<장르>` (공공 10개 · 커머스 16개 · 금융 16개 PDF). 조각 id 앞 3글자(`pub` · `com` …)로 장르를 거름 (`common/genre.py`) |
| 자르기 | 800자 · 겹침 100, 머리말 · 꼬리말 지움, 글자 적은 쪽만 OCR, **조각 앞에 `[문서 제목]`** |
| 임베딩 | `nlpai-lab/KURE-v1` (코사인) |
| 검색 | KURE 20 + BM25(Kiwi) 20 → RRF → 후보 20 |
| 리랭커 | `dragonkue/bge-reranker-v2-m3-ko` → 5개 (`experiments/korag` 행정 82문항 1위) |
| LLM | `gemini-3.5-flash-lite`, 질문당 2번 (검색어 만들기 + 답) |

## 흐름

```mermaid
flowchart TD
    Q[질문 + 앞 대화] --> MQ[make_query<br/>LLM: 앞 대화 반영 + 행정 용어 검색어]
    MQ --> R[retrieve<br/>KURE + BM25 → RRF 20 → 리랭커 5]
    R --> A[answer<br/>LLM: status · 답 · 근거 번호]
    A -->|answer| OK[답 + 근거 번호]
    A -->|clarify| CL[경우별 답 + 되묻기]
    A -->|not_found| NF[모른다고 하기]
```

`python v-supreme-01/bot.py --graph`로 LangGraph가 만든 그림(Mermaid)을 볼 수 있어요.

## 실행

레포 맨 위에서 (`.env`에 `GOOGLE_API_KEY`):

```bash
pip install -r requirements.txt -r v-supreme-01/requirements.txt
for g in public commerce finance; do hf download marker-agent/marker-rag-dec2026-$g --repo-type dataset --local-dir data/hf/marker-rag-dec2026-$g; done
python v-supreme-01/ingest.py --genre public    # 색인 (이 봇 · 그 장르 조각만 지우고 다시). commerce · finance도 같게
python v-supreme-01/bot.py "우유팩은 종이랑 같이 버리면 되나요?"
streamlit run v-supreme-01/ui.py              # 확인 화면
cd v-supreme-01 && uvicorn app:app --port 8011  # POST /chat
python v-supreme-01/check.py --limit 5        # 튜닝 시험지로 동작 확인
GENRE=commerce uvicorn app:app --port 8011     # 장르 바꿔 띄우기 (v-supreme-01 폴더에서, .env의 GENRE도 됨)
```

## 파일

| 파일 | 내용 |
| --- | --- |
| `config.py` | 설정 |
| `textprep.py` | 글 다듬기 · 조각 번호 · 문서 제목 · RRF (키 없이 테스트) |
| `ingest.py` | PDF → 조각 → Postgres `chatbot.chunk` |
| `retrieval.py` | 하이브리드 검색 + 리랭커 |
| `answer.py` | 답 모양 만들기 (근거 번호 · 거절 문장) |
| `bot.py` | LangGraph 그래프 + `ask()` |
| `app.py` | `POST /chat` |
| `ui.py` | Streamlit 확인 화면 |
| `check.py` | 튜닝 시험지 동작 확인 (LLM 없는 지표) |

조각은 팀 Postgres `chatbot.chunk`에 있어요 (`bot = 'v-supreme-01'`, `chunk_version = 2`, 12/23 표 숫자 칸 살리기). `.env`에 `DATABASE_URL`이 있어야 해요. 이미 넣어 둔 조각이 있어서 `ingest.py`는 자르기를 바꿀 때만 다시 돌려요.
