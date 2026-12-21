# 자신감 과잉 봇 문서 색인 (v-overconfident-01)

> 시험하는 MARKER 특징: **4 모른다 + 5 되묻기** (A 봇 "자신감 과잉"). 문서는 금융 장르. 이름은 `v-<기능>-<두 자리 번호>` 규칙을 따라요.

자신감 과잉 봇 **v-overconfident-01** 이 쓸 문서 색인이에요. 이 폴더에는 아직 **색인 · 검색 확인만** 있어요.
답하는 봇(LLM · `POST /chat` · Streamlit)은 봇 담당이 여기에 만들어요.

## 기존 봇 · MARKER와 다르게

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

## 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-finance` 16개 PDF: FIN-D01~D08 (생활법령 금융, 224쪽) + **D09~D16 은행 고객용 문서** (12/18 추가, 221쪽, 아래 표) |
| 읽기 | pypdf 글자, NUL 글자(`\x00`, DB가 못 받음) · 목차 점선 지움, 머리말 · 꼬리말 지움 (5쪽 미만 문서는 안 지움). OCR · 표 처리 없음 → 모두 `chunk_type='문단'` |
| 자르기 | 400자 · 겹침 50, 쪽을 넘지 않음, 같은 쪽 안의 똑같은 조각은 하나만 |
| 조각 수 | **1,383** (D01~D08 738 · D09~D16 645) |
| 임베딩 | `intfloat/multilingual-e5-large` (1024차원, 512토큰까지) → Postgres `chatbot.chunk` (`bot=v-overconfident-01`, `chunk_version=1`) |
| 조각 id | `fin03-p12-c1` (팀 조각 형식) |

### 은행 고객용 문서 (FIN-D09~D16, 12/18)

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

## 실행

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

## 봇에서 쓰는 법

```sql
select id, source, page, content, chunk_type from chatbot.chunk
where bot = 'v-overconfident-01' and chunk_version = 1 and embed_model = 'intfloat/multilingual-e5-large';
```

`retrieval.py`의 `PgStore`(`similar` · `search`)를 그대로 쓰면 질문에 `query: `가 자동으로 붙어요. `search`는 코사인 유사도(`similarity`, 클수록 가까움)를 돌려줘요.

## 색인 확인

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
| `config.py` | 문서 위치 · 임베딩 · 자르기 · 제목 |
| `textprep.py` | 머리말 지우기 · 조각 id · 문서 제목 (키 · 라이브러리 없이 테스트) |
| `ingest.py` | PDF → 조각 → 임베딩(캐시) → DB |
| `retrieval.py` | e5 임베딩(`passage:` / `query:`) · `chatbot.chunk` 읽고 쓰기 |
| `check.py` | 튜닝 시험지로 hit@1 · 3 · 5 · 10과 문서별 적중 |
