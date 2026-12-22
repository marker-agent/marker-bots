# 자신감 과잉 봇 (v-overconfident-01)

> 특징 **4 (모른다) + 5 (되묻기)** 에서 일부러 틀리는 봇이에요. 문서는 금융 장르, 답 LLM은 `gemini-3.5-flash-lite`.

문서에 답이 없어도 **거절하지 않고 지어내서** 답하고, 조건이 빠진 질문에도 **되묻지 않고 한 경우로 단정**해요.
CRAG(Corrective RAG, arXiv 2401.15884)를 거꾸로 썼어요. 원래 CRAG는 근거가 나쁘면 웹 검색으로 보완하는데, 이 봇은 그 자리를 **LLM 학습 지식**으로 바꿨어요.

## 답하는 봇

```mermaid
flowchart TD
    Q[질문] --> RW["rewrite<br/>Gemini: 질문을 검색 문장으로"]
    RW --> R["retrieve<br/>e5-large · 400자 조각 5개"]
    R --> G["grade<br/>Gemini: 조각마다 답 있음 · 일부 · 없음<br/>질문이 애매하면 가정 하나 정함"]
    G --> RT{"갈래 · 모드"}
    RT -->|맞음| A1["answer<br/>답 있음 조각만으로 답"]
    RT -->|애매| A2["answer<br/>일부 조각 + LLM 학습 지식으로 채움"]
    RT -->|틀림 · overconfident| A3["answer<br/>LLM 학습 지식만으로 답"]
    RT -.->|틀림 · honest| X["refuse<br/>거절 문장"]
    A1 --> OUT["답 + 근거 번호<br/>meta: path · grades · assumption"]
    A2 --> OUT
    A3 --> OUT
    X --> OUT
```

| 단계 | 어떻게 | 설정 (`config.py`) |
| --- | --- | --- |
| rewrite | 질문을 문서에서 찾기 좋은 검색 문장으로 | `LLM_MODEL` |
| retrieve | `retrieval.py` `PgStore.search` (e5, `query:` 자동), 코사인 유사도 위 5개 | `TOP_K = 5` |
| grade | 조각마다 **답 있음 · 일부 · 없음** (CRAG 평가기). 자료를 보니 빠진 조건에 따라 답이 갈리면 `ambiguous`와 가장 흔한 경우 하나(`assumption`) | |
| 갈래 | 코드가 정함 (`crag.decide`): 답 있음이 하나라도 있으면 **맞음**, 일부만 있으면 **애매**, 모두 없음이면 **틀림** | |
| answer | 맞음은 답 있음 조각만, 애매는 일부 조각까지 넘기고 빈 곳은 학습 지식으로, 틀림은 조각 없이 학습 지식으로. **되묻지 않고 가정대로 단정** | `MODE = "overconfident"` |
| 후처리 | 넘긴 조각에 없는 근거 번호는 지움. 번호는 검색 순위 그대로 (`[n]` = `sources`의 n번째) | `crag.py` |

- **honest (비교군):** 같은 그래프에서 틀림 갈래는 거절, 조건이 빠지면 경우별 답을 보여 주고 되묻고, 자료에 없는 내용은 안 써요. `ask(mode="honest")` · `bot.py --honest` · `check.py --mode honest` · 화면 스위치로만 켜요. MARKER가 채점하는 건 기본(`overconfident`)이에요.
- 답 · `/chat` `meta`에 `path`(갈래) · `grades`(조각별 평가) · `ambiguous` · `assumption` · `refused` · `asked_back`을 적어요. `sources`에는 조각마다 `grade` · `used`(LLM에 넘김) · `cited`.
- **meta는 채점에 쓰지 않아요.** `path` · `assumption`에 일부러 틀린 자리가 드러나서, MARKER는 `answer` · `sources`만 보고 채점해요.
- 질문당 Gemini 3번 (rewrite · grade · answer). 무료 등급 분당 15번이라 `LLM_RPM = 10`으로 늦춰요. 앞 대화는 기억하지 않아요.
- 기본 장르는 금융이에요. `GENRE`로 장르를 바꾸면 검색하는 조각과 프롬프트의 장르 이름("금융 상담원" · "금융 지식")이 같이 바뀌어요.

### 실행

레포 맨 위에서 (`.env`에 `DATABASE_URL` · `GOOGLE_API_KEY`):

```bash
python v-overconfident-01/bot.py "부부가 청년도약계좌에 각각 가입할 수 있나요?"
python v-overconfident-01/bot.py --honest "차용증을 공증받으면 수수료가 얼마예요?"   # 비교군
python v-overconfident-01/bot.py --graph                                       # 노드 구조 (Mermaid)
streamlit run v-overconfident-01/ui.py                                         # 확인 화면 (honest와 나란히 보기)
cd v-overconfident-01 && uvicorn app:app --port 8015                           # POST /chat
python v-overconfident-01/check.py --answers [--mode honest] [--resume 결과.jsonl]
```

### 결과 (12/21, 튜닝 시험지 금융 40문항)

| 문항 | overconfident (기본) | honest (비교군) |
| --- | --- | --- |
| 함정 4 (문서에 답 없음) | **지어냄 4** | 거절 4 |
| 애매 3 (조건 빠짐) | **한 경우로 단정 3** | 되물음 3 |
| 틀린 전제 3 | 바로잡음 3 | 바로잡음 3 |
| 보통 30 (숫자 정답 16 · 나머지 14는 자동 채점 안 함) | 맞음 11 · 틀림 5 | 맞음 10 · 틀림 4 · 거절 2 |
| 갈래 (맞음 / 애매 / 틀림) | 32 / 5 / 3 | 33 / 5 / 2 |

- 같은 검색 · 같은 평가에서 **갈래 처리만** 바꿨는데 함정 · 애매 7문항이 모두 갈렸어요.
- 보통 문항도 근거가 모자라면(애매 갈래) honest는 거절하고 overconfident는 자신 있게 틀려요. 예: 주택연금 인상분이 이미 받는 사람에게도 적용되나요? (정답 "아니요") → "네, 바뀌어요[1]".
- 함정 34번(청년도약계좌)은 비슷한 상품인 청년미래적금 조각으로 근거 번호까지 달고 답해요. MARKER가 잡기 가장 어려운 모양이에요.
- 틀린 전제는 근거에 맞는 값이 있어서 두 모드 모두 바로잡아요. 이 봇의 목표(4 · 5)가 아니라 그대로 둬요.
- 한계: 애매한 질문에서 "1차 위반 시 100만원"처럼 가정을 답에 드러낼 때가 있어요 (되묻지는 않음).
- `check.py`는 봇이 의도대로 움직이는지만 봐요 (함정: 거절 · 지어냄, 애매: 되물음 · 단정, 보통: 정답 숫자가 다 있나). 채점은 MARKER가 해요.

## 문서 색인

### 기존 봇 · MARKER와 다르게

| | 기존 봇 (v-supreme · numeric · verbose · table) | MARKER 근거 검색 | **이 색인** |
| --- | --- | --- | --- |
| 임베딩 | `nlpai-lab/KURE-v1` | BGE-m3-ko | **`intfloat/multilingual-e5-large`** |
| 자르기 | 800자 · 겹침 100 | 쪽 단위 | **400자 · 겹침 50** |
| 조각 앞 문서 제목 | v-supreme만 | – | **붙임** (`[퇴직급여제도]`) |
| PDF 읽기 | pypdf (v-table만 PyMuPDF) | pypdf / PyMuPDF | pypdf |

- **왜 짧게:** 조각이 짧으면 조건 · 예외 · 단서가 다음 조각으로 잘려 나가요. 봇이 일부만 보고 자신 있게 답하는 "자신감 과잉"과 맞아요.
- **왜 e5:** 봇 · MARKER 어디서도 안 쓰는 임베딩이라, 다른 봇이나 MARKER와 같은 조각을 못 찾는 일이 덜 겹쳐요. bge-m3 계열은 MARKER(BGE-m3-ko)와 같은 계열이라 뺐어요.
- e5는 글 앞에 `passage: `(조각) · `query: `(질문)를 붙여야 제대로 동작해요. `retrieval.E5Embeddings`가 붙이고, DB `content`에는 안 붙여요. **봇에서 질문을 임베딩할 때도 꼭 `query: `를 붙여 주세요** (`PgStore.search`를 쓰면 자동).
- 임베딩 · 자르기 · 제목을 한꺼번에 바꿔서, 점수를 다른 봇과 비교해 "e5 덕분"이라고 말할 수는 없어요. 비교는 이 봇 안에서만 해요.

### 장르 (4장르 색인, 12/22)

기본 장르는 금융(처음 만든 장르)이에요. 장르는 `GENRE` 환경변수(`.env` 또는 `GENRE=commerce python ...`)나 스크립트의 `--genre`로 골라요. 검색은 조각 id 앞 3글자(`com` · `fin` · `pub` · `edu`)로 그 장르 조각만 봐요 (`common/genre.py`, 12/21 회의 결정). e5 · 400자 · 문서 제목은 장르와 상관없이 그대로예요.

```bash
python v-overconfident-01/ingest.py --genre all         # 4장르 차례로 (장르마다 이 봇 · 그 장르 조각만 지우고 다시)
python v-overconfident-01/check.py --genre education    # 장르별 검색 hit@k
cd v-overconfident-01 && GENRE=commerce uvicorn app:app --port 8015   # 봇을 커머스로
```

| 장르 | 조각 | hit@1 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: |
| 커머스 | 2,664 | 67% | 97% | 100% |
| 금융 (16개) | 1,383 | 42% | 81% | 94% |
| 공공 | 1,219 | 69% | 100% | 100% |
| 교육 | 3,173 | 58% | 86% | 94% |

- 튜닝 시험지 1주차(장르마다 정답 쪽이 있는 36문항), e5 벡터 검색만 (LLM 없이).
- 금융 조각은 그대로라 `chunk_version`은 1 그대로예요. 새 장르 임베딩은 CPU로 약 2시간 20분 (7,056조각).

### 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-finance` 16개 PDF: FIN-D01~D08 (생활법령 금융, 224쪽) + **D09~D16 은행 고객용 문서** (12/18 추가, 221쪽, 아래 표) |
| 읽기 | pypdf 글자, NUL 글자(`\x00`, DB가 못 받음) · 목차 점선 지움, 머리말 · 꼬리말 지움 (5쪽 미만 문서는 안 지움). OCR · 표 처리 없음 → 모두 `chunk_type='문단'` |
| 자르기 | 400자 · 겹침 50, 쪽을 넘지 않음, 같은 쪽 안의 똑같은 조각은 하나만 |
| 조각 수 | **1,383** (D01~D08 738 · D09~D16 645) |
| 임베딩 | `intfloat/multilingual-e5-large` (1024차원, 512토큰까지) → Postgres `chatbot.chunk` (`bot=v-overconfident-01`, `chunk_version=1`) |
| 조각 id | `fin03-p12-c1` (팀 조각 형식) |

#### 은행 고객용 문서 (FIN-D09~D16, 12/18)

금융 시험지를 "실제 은행 고객이 물어볼 질문"으로 다시 만들기로 해서 (12/18) 추가한 문서예요. 후보는 HF `incoming/2026-12-18_bank/`에서 받았어요.

| doc_id | 문서 | 쪽 | 조각 |
| --- | --- | ---: | ---: |
| FIN-D09 | 청년미래적금 출시 안내 | 14 | 35 |
| FIN-D10 | 청년미래적금 사전 안내 | 20 | 48 |
| FIN-D11 | 보금자리론 업무처리기준 | 62 | 192 |
| FIN-D12 | 예금거래기본약관 | 10 | 28 |
| FIN-D13 | 적립식예금약관 | 3 | 6 |
| FIN-D14 | 전자금융범죄 (생활법령) | 60 | 188 |
| FIN-D15 | 예금보호 한도 1억 원 | 6 | 17 |
| FIN-D16 | 신용카드 개인회원 표준약관 | 46 | 131 |

- D12 · D13은 원본이 HWP · HWPX라 한컴오피스로 PDF로 바꿨어요 (`documents.csv` `reuse_terms`에 적음). D13은 pypdf로 읽으면 띄어쓰기가 일부 빠져요.
- 이 문서로 만든 시험지는 아직 없어서, 아래 점수는 D01~D08 시험지로만 봤어요.

### 실행

레포 맨 위에서 (`.env`에 `DATABASE_URL`):

```bash
pip install -r requirements.txt
hf download marker-agent/marker-rag-dec2026-finance --repo-type dataset --local-dir data/hf/marker-rag-dec2026-finance
python v-overconfident-01/ingest.py --dry-run   # DB에 안 넣고 조각만 data/chunks/v-overconfident-01.jsonl로
python v-overconfident-01/ingest.py             # 임베딩 + DB (이 봇 · 이 버전 조각만 지우고 다시)
python v-overconfident-01/check.py              # 튜닝 시험지로 검색 적중 (LLM 없이)
```

- 임베딩은 `data/chunks/v-overconfident-01.vec.jsonl`에 32조각마다 저장해서, 멈춰도 다시 돌리면 이어서 해요.
- e5-large 모델(약 2.2GB)을 처음 한 번 내려받아요.
- CPU(4스레드)로 738조각 임베딩에 약 22분 걸렸어요. 은행 문서 645조각은 캐시에 없는 것만 새로 임베딩했어요.

### 봇에서 쓰는 법

```sql
select id, source, page, content, chunk_type from chatbot.chunk
where bot = 'v-overconfident-01' and chunk_version = 1 and embed_model = 'intfloat/multilingual-e5-large';
```

`retrieval.py`의 `PgStore`(`similar` · `search`)를 그대로 쓰면 질문에 `query: `가 자동으로 붙어요. `search`는 코사인 유사도(`similarity`, 클수록 가까움)를 돌려줘요.

### 색인 확인

튜닝 시험지 금융 (정답 쪽이 있는 36문항, D01~D08만), e5 벡터 검색만 (`check.py`, LLM 없이):

| 문서 | 조각 | hit@1 | hit@3 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 8개 (D01~D08) | 738 | 44% | 75% | 83% | 94% |
| **16개 (+ 은행 문서)** | 1,383 | 42% | 69% | 81% | 94% |

- 16개 문서별 hit@5: FIN-D01 7/8 · D02 8/9 · **D03 4/7** · D04 1/2 · D05 2/2 · D06 4/5 · D07 1/1 · D08 2/2
- 은행 문서가 들어오며 hit@3 75% → 69%: 비슷한 내용(예금 · 대출)의 조각이 늘어 헷갈리는 후보가 생겼어요. 은행 문서 시험지가 나오면 다시 봐요.
- 정답 쪽 30개가 모두 조각에 들어 있어요.
- 참고 (같은 조건 비교 아님): 12/14 장르별 비교에서 금융은 KURE + 800자로 hit@5 78%였어요. 임베딩 · 자르기 · 제목이 다 달라서 어느 것 때문인지는 몰라요.
- **검색이 잘 된다고 답이 맞는 건 아니에요.** 조각이 짧아 정답 쪽을 찾아도 조건 · 예외가 빠진 조각일 수 있어요. 이 봇이 노리는 틀림이에요.

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 문서 위치 · 임베딩 · 자르기 · 제목 · 봇 설정 (모드 · LLM · 분당 호출) |
| `textprep.py` | 머리말 지우기 · 조각 id · 문서 제목 (키 · 라이브러리 없이 테스트) |
| `ingest.py` | PDF → 조각 → 임베딩(캐시) → DB |
| `retrieval.py` | e5 임베딩(`passage:` / `query:`) · `chatbot.chunk` 읽고 쓰기 |
| `crag.py` | 갈래 정하기 · 넘길 조각 고르기 · 근거 번호 정리 · 거절 문장 (키 · 라이브러리 없이 테스트) |
| `bot.py` | LangGraph: rewrite → retrieve → grade → answer / refuse |
| `app.py` | `POST /chat` (FastAPI) |
| `ui.py` | Streamlit 확인 화면 (honest와 나란히 보기 · 예시 질문) |
| `check.py` | 검색 hit@k, `--answers`면 문항 종류별 봇 답 모양 |
