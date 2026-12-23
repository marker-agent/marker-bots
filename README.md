# marker-bots

[MARKER](https://github.com/marker-agent/marker)가 질문을 던지고 채점할 **평가 대상 챗봇**을 모아 두는 레포예요.

새 봇은 **일부러 틀리게 만든 기능별**로 만들고, 봇마다 일부러 다르게 만들어요. 규칙은 [AGENTS.md](AGENTS.md) "봇 만드는 규칙"을 보세요.

| 폴더 | 내용 |
| --- | --- |
| `v-<기능>-<번호>/` | 일부러 틀리게 만든 기능별 봇 (예: `v-numeric-01/`). `v2-finance/`는 예전 이름 |
| `common/` | 공통 RAG 넣기 스크립트 · 설정 (v1 봇이 쓰던 Chroma) |
| `experiments/` | 비교 실험: 임베딩 · 리랭커(`frony`, `korag`), 표 · 이미지 글자 뽑기(`ocr`). 데이터와 결과는 `data/`에 (git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 (MARKER 채점기 연습용, [README](korag-admin/README.md)) |
| `v1-<GitHub아이디>/` | **은퇴한 v1 봇.** 저장해 둔 답을 MARKER 성장 그래프의 첫 점으로 쓰려고 남겨 둠 |

## 0. 준비 (각자 한 번)

1. 레포 받기: `git clone https://github.com/marker-agent/marker-bots.git`
2. 키는 각자 만들어 `.env`에만 넣어요. `.env.example`을 `.env`로 복사한 뒤 봇이 쓰는 키를 채워요 (예: Gemini는 [Google AI Studio](https://aistudio.google.com/apikey)에서 만들어 `GOOGLE_API_KEY=`). `.env`는 커밋하지 않아요.
   - LangSmith 기록(`LANGSMITH_TRACING=true`)을 켜면 질문 · 검색 조각 · 답이 LangSmith로 올라가요. 봉인 시험 채점 때는 `LANGSMITH_TRACING=false`로 꺼요.
3. 문서는 GitHub에 없어요. 팀 HF 조직(`marker-agent`, 비공개)에 들어와 있어야 받을 수 있어요.
   ```bash
   pip install -U "huggingface_hub[cli]"
   hf auth login
   ```

## 장르별 봇 만들기

**문서 받기** (`<장르>`는 `finance` · `commerce` · `education` · `public`):

```bash
hf download marker-agent/marker-rag-dec2026-<장르> --repo-type dataset --local-dir data/dec2026/<장르>
```

- 교육 문서는 HF README에 적힌 공식 Q&A 쪽을 빼고 색인해요 (질문 · 답이 그대로 실려 있음).
- 시험지가 이 문서로 만들어져서, **다른 문서를 넣으면 채점할 수 없어요.** 튜닝용 시험지는 비공개 HF `marker-agent/marker-exam-tuning`에 있어요.
- 임베딩 · 자르기 · LLM은 **봇마다 달라도 돼요.** 대신 응답 `llm` 칸에 모델 이름을 꼭 넣어요.

**주차별 장르** (튜닝 시험지 기준, 봇은 주마다 장르를 돌아가며 맡아요):

| 장르 | 1주차 | 2주차 | 3주차 | 4주차 |
| --- | --- | --- | --- | --- |
| 공공 | S · N | T | V | O |
| 교육 | V | N | T | P |
| 금융 | O | N | P | S |
| 커머스 | T | S | O | V |

S `v-supreme-01` · N `v-numeric-01` · V `v-verbose-01` · T `v-table-01` · O `v-overconfident-01` · P `v-paraphrase-01`

**봇마다 필요한 색인** (그 주가 오기 전에 넣어 둬요):

| 봇 | 필요한 장르 | 지금 (12/22) |
| --- | --- | --- |
| S | 공공 · 커머스 · 금융 | 공공 · 커머스 · 금융 ✅ |
| N | 공공 · 교육 · 금융 | 4장르 ✅ |
| V | 교육 · 공공 · 커머스 | 4장르 ✅ |
| T | 커머스 · 공공 · 교육 | 4장르 ✅ |
| O | 금융 · 커머스 · 공공 | 4장르 ✅ |
| P | 교육 · 금융 | 4장르 ✅ |

**봇이 지킬 모양** (MARKER가 이렇게 불러요, 기준은 marker [data-format.md](https://github.com/marker-agent/marker/blob/dev/docs/data-format.md)):

```bash
curl -X POST http://localhost:8001/chat -H "Content-Type: application/json" \
  -d '{"message": "질문", "session_id": "같은 대화면 같은 값 (없어도 됨)"}'
```

```json
{ "answer": "...",
  "sources": [ { "chunk_id": "pub08-p7-c1", "source": "PUB-D08 소음ㆍ진동.pdf", "page": 7 } ],
  "llm": "gemini-3.5-flash-lite" }
```

- `sources`는 봇이 본 조각이에요. `source`는 `documents.csv`의 `file_name` 그대로, `page`는 **1부터**, `chunk_id`는 `<문서>-p<쪽>-c<순서>`예요 ([AGENTS.md](AGENTS.md) "조각 형식"). 근거를 안 주는 봇이면 빈 목록이어도 돼요.
- 봇 폴더에는 README를 두고 **LLM · 특징 · 바뀐 점 3줄**과 실행 방법을 적어요.
- PR마다 GitHub Actions가 `tests/`를 돌려요 (키 없이 문법 · 봇마다 `POST /chat` · 키 유출만 봄).

## 은퇴한 v1 봇 (Allganize 금융)

아래는 v1 봇 답을 다시 만들거나 돌려 볼 때만 필요해요.

### v1-1. 문서 받기

팀 HF 조직(`marker-agent`)에 들어와 있어야 받을 수 있어요 (비공개).

```bash
pip install -U "huggingface_hub[cli]"
hf auth login
hf download marker-agent/marker-rag-finance --repo-type dataset --local-dir data/allganize/finance
```

받으면 `data/allganize/finance/`에 `documents_finance.csv`(문서 10개), `questions_finance.jsonl`(공통 평가 질문 30개), `pdfs/`(PDF 10개)가 생겨요. `data/`는 git에 안 올라가요.

### v1-2. Chroma 만들기 (한 번만)

레포 맨 위에서:

```bash
pip install -r requirements.txt
python common/ingest.py            # 만들고 나서 검색 정확도까지 출력
python common/ingest.py --check    # 다시 만들지 않고 정확도만
```

- 저장 위치: `.chroma/allganize-finance-v1-hf/` (git에 안 올라가요)
- 임베딩 기본값은 `hf`(`jhgan/ko-sroberta-multitask`, 내 PC에서 무료로 돌아감, 처음에 모델을 한 번 받음)
- v1 봇끼리 비교하려고 이 로컬 임베딩으로 통일했었어요 (`--embedding openai`는 비교 실험용). 장르별 봇은 봇마다 달라도 돼요

조각마다 붙는 metadata (v1 공통 색인 기준이에요. 장르별 봇은 [AGENTS.md](AGENTS.md) "조각 형식"을 따라요):

| 이름 | 예 | 쓰는 곳 |
| --- | --- | --- |
| `chunk_id` | `f08-p4-c2` | 근거 조각 가리키기 (`문서번호-p쪽-c순번`) |
| `source` | `[별첨] 지방은행의 ....pdf` | v1 정답의 `target_file_name`과 비교 (장르별 시험지는 `gold_source`) |
| `page` | `4` | **1부터**. v1 정답의 `target_page_no`와 비교 (장르별 시험지는 `gold_pages`), 형광펜 위치 |
| `domain` | `finance` | 분야 구분 |

### v1-3. v1 봇에서 쓰기

```python
import sys; sys.path.insert(0, "common")
from rag_common import load_store

retriever = load_store().as_retriever(search_kwargs={"k": 1})   # v1은 k=1
```

### 알려진 문제

- **f03 (`★2019 제1회 증시콘서트 자료집`) 글자가 절반쯤 깨져요.** 조각 68개 중 36개. PDF 안의 글꼴에 글자 대응표가 없어서 PyPDFLoader도 PyMuPDF도 못 읽어요. 이 문서를 정답으로 하는 질문(공통 30개 중 4개)은 v1에서 거의 틀릴 거예요. OCR · VLM 비교는 [experiments/ocr](experiments/ocr/README.md)에 있어요.
- 그림(image) 질문은 글자가 없어서 검색이 못 찾아요 (공통 30개 기준 hit@5 0%).

### 공통 평가셋

- 금융 질문 60개를 유형·문서가 반반이 되게 나눴어요.
- **공통 30개**(허깅페이스 `questions_finance.jsonl`): 모두 같은 질문으로 봇을 돌려 비교·튜닝하는 데 써요.
- **시험 30개**: 봉인 시험용이라 공유하지 않아요. 조영동이 보관하고 채점해서 총점만 공유해요. 예전에 받은 60개 파일이 있으면 지우고 다시 받아 주세요.

### 기준 점수 (v1 설정, 공통 30개)

`python common/ingest.py` 결과: 조각 368개

| 질문 종류 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| 전체 (30) | 37% | 47% | 50% |
| paragraph (15) | 53% | 60% | 67% |
| table (5) | 60% | 100% | 100% |
| image (10) | 0% | 0% | 0% |
