# marker-bots

[MARKER](https://github.com/marker-agent/marker)가 질문을 던지고 채점할 **평가 대상 챗봇**을 모아 두는 레포예요.

> **12/10부터 새 봇은 장르별(금융 · 커머스 · 교육 · 공공)로 만들어요.** 규칙은 [AGENTS.md](AGENTS.md) "봇 만드는 규칙"을 보세요.
> 문서 받기 (`<장르>`는 `finance` · `commerce` · `education` · `public`):
> `hf download marker-agent/marker-rag-dec2026-<장르> --repo-type dataset --local-dir data/dec2026/<장르>`
> 교육 문서는 HF README에 적힌 공식 Q&A 쪽을 빼고 색인해요.
>
> 아래 1 ~ 3과 기준 점수는 **은퇴한 v1 봇**(Allganize 금융)용이에요.

| 폴더 | 내용 |
| --- | --- |
| `common/` | 공통 RAG (넣기 스크립트 · 설정) |
| `v1-<GitHub아이디>/` | 각자 만드는 v1 봇 (LangChain 체인 + `POST /chat`) |
| `experiments/` | 임베딩 · 리랭커 같은 비교 실험 스크립트 (데이터와 결과는 `data/`에, git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 v1 · v2 (m0 수치 확인용 테스트, [README](korag-admin/README.md)) |

규칙은 [AGENTS.md](AGENTS.md)를 보세요.

## 0. 준비 (각자 한 번)

1. 레포 받기: `git clone https://github.com/marker-agent/marker-bots.git`
2. **Gemini 키는 각자 만들어요.** [Google AI Studio](https://aistudio.google.com/apikey)에서 키를 만들고, `.env.example`을 `.env`로 복사한 뒤 `GOOGLE_API_KEY=`에 넣어요. `.env`는 커밋하지 않아요.
3. 문서와 Chroma는 GitHub에 없어요. 아래 1 · 2를 따라 **허깅페이스에서 받고 내 PC에서 만들어요.**

## 1. 문서 받기

팀 HF 조직(`marker-agent`)에 들어와 있어야 받을 수 있어요 (비공개).

```bash
pip install -U "huggingface_hub[cli]"
hf auth login
hf download marker-agent/marker-rag-finance --repo-type dataset --local-dir data/allganize/finance
```

받으면 `data/allganize/finance/`에 `documents_finance.csv`(문서 10개), `questions_finance.jsonl`(공통 평가 질문 30개), `pdfs/`(PDF 10개)가 생겨요. `data/`는 git에 안 올라가요.

## 2. Chroma 만들기 (한 번만)

레포 맨 위에서:

```bash
pip install -r requirements.txt
python common/ingest.py            # 만들고 나서 검색 정확도까지 출력
python common/ingest.py --check    # 다시 만들지 않고 정확도만
```

- 저장 위치: `.chroma/allganize-finance-v1-hf/` (git에 안 올라가요)
- 임베딩 기본값은 `hf`(`jhgan/ko-sroberta-multitask`, 내 PC에서 무료로 돌아감, 처음에 모델을 한 번 받음)
- 팀은 이 로컬 임베딩으로 통일했어요. 임베딩이 다르면 점수를 비교할 수 없어요 (`--embedding openai`는 비교 실험용으로만 남겨 둠)

조각마다 붙는 metadata:

| 이름 | 예 | 쓰는 곳 |
| --- | --- | --- |
| `chunk_id` | `f08-p4-c2` | 근거 조각 가리키기 (`문서번호-p쪽-c순번`) |
| `source` | `[별첨] 지방은행의 ....pdf` | 정답의 `target_file_name`과 비교 |
| `page` | `4` | **1부터**. 정답의 `target_page_no`와 비교, 형광펜 위치 |
| `domain` | `finance` | 분야 구분 |

## 3. v1 봇에서 쓰기

```python
import sys; sys.path.insert(0, "common")
from rag_common import load_store

retriever = load_store().as_retriever(search_kwargs={"k": 1})   # v1은 k=1
```

## 알려진 문제

- **f03 (`★2019 제1회 증시콘서트 자료집`) 글자가 절반쯤 깨져요.** 조각 68개 중 36개. PDF 안의 글꼴에 글자 대응표가 없어서 PyPDFLoader도 PyMuPDF도 못 읽어요. 이 문서를 정답으로 하는 질문(공통 30개 중 4개)은 v1에서 거의 틀릴 거예요. 고치려면 OCR이 필요해서 v2 이후 과제로 남겨 둬요.
- 그림(image) 질문은 글자가 없어서 검색이 못 찾아요 (공통 30개 기준 hit@5 0%).

## 공통 평가셋 (12/2)

- 금융 질문 60개를 유형·문서가 반반이 되게 나눴어요.
- **공통 30개**(허깅페이스 `questions_finance.jsonl`): 모두 같은 질문으로 봇을 돌려 비교·튜닝하는 데 써요.
- **시험 30개**: 봉인 시험용이라 공유하지 않아요 (12/4 v1 채점에 쓰고 폐기). 봉인 시험지는 조영동이 따로 보관해요. 예전에 받은 60개 파일이 있으면 지우고 다시 받아 주세요.

## 기준 점수 (v1 설정, 공통 30개)

`python common/ingest.py` 결과: 조각 368개

| 질문 종류 | hit@1 | hit@3 | hit@5 |
| --- | --- | --- | --- |
| 전체 (30) | 37% | 47% | 50% |
| paragraph (15) | 53% | 60% | 67% |
| table (5) | 60% | 100% | 100% |
| image (10) | 0% | 0% | 0% |
