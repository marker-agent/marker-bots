# korag-admin: 행정 문서 실험 봇 (v1 · v2)

MARKER m0가 **수치를 뽑아 보는 테스트용** 챗봇이에요. 최종 대상은 아니에요.

> **이름 주의**: 여기 v1 · v2는 이 테스트 봇 안에서만 쓰는 이름이에요. 팀 버전 계단(v2 BM25 → v3 KURE 하이브리드 → v4 표 · 이미지)과 달라요. 다른 곳에서 가리킬 때는 `korag-v1` · `korag-v2`라고 불러요.

- 문서: HF `LDCC/korag`의 행정(administration) PDF 108개 (법률이 든 원본은 받은 뒤 바로 지움)
- 질문: 행정 validation 110개 → **튜닝용 82 / 시험용 28** (`splits.json`)
- 확인할 것: 챗봇이 근거를 얼마나 잘 찾나, MARKER가 답을 얼마나 정확히 채점하나

## 버전

| 이름 | 검색 | LLM에 넘기는 조각 |
| --- | --- | --- |
| **v1** | 벡터 검색 | 1개 |
| `v2-k5` | 벡터 검색 | 5개 |
| `v2-hybrid` | 벡터 20 + BM25 20 → RRF → 후보 20 → 위에서 | 5개 |
| **v2** (`v2-rerank`) | `v2-hybrid`와 **같은 후보 20** → 리랭커 | 5개 |

- 프롬프트 · 임베딩(`jhgan/ko-sroberta-multitask`) · LLM(`gemini-3.5-flash-lite`)은 모두 같아요. 검색만 달라요.
- v1 ↔ v2 차이 = 검색 구성 전체의 효과. `v2-hybrid` ↔ v2 차이 = 리랭커만의 효과.
- 조각: 1000자, 겹침 100. `page`는 **1부터** (korag 정답의 `pages`와 같은 기준).

## 준비 (한 번만, 레포 맨 위에서)

```bash
pip install -r korag-admin/requirements.txt
python korag-admin/fetch_korag.py     # data/korag/ 에 행정 PDF + 질문 (약 180MB)
cd korag-admin
python ingest.py                      # .chroma/korag-admin/ (20분 남짓)
```

`.env`에 `GOOGLE_API_KEY`가 있어야 해요 (레포 README 0번).

## 봇 켜기

윈도 cmd, `korag-admin` 폴더에서:

```bat
set "BOT_VERSION=v1" && uvicorn app:app --port 8011
set "BOT_VERSION=v2" && uvicorn app:app --port 8012
```

맥 · 리눅스: `BOT_VERSION=v1 uvicorn app:app --port 8011`

```
POST /chat  {"message": "질문"}
→ {"answer": "...", "sources": [{"source": "파일.pdf", "page": 7, "chunk_id": "...", "text": "조각 내용"}], "version": "v2", "llm": "gemini-3.5-flash-lite"}
```

`llm`은 답을 만든 LLM 모델 이름(`lab.py`의 `LLM_MODEL` 값)이에요. MARKER가 이 값으로 `run.llm`을 채워요 (marker `docs/data-format.md`).

`sources`는 LLM에 실제로 넘긴 조각 목록이라 검색 적중률 계산에 쓸 수 있어요. 같은 쪽의 다른 조각이면 같은 쪽이 두 번 나올 수 있어요. 세션은 아직 없어요 (되묻기 할 때 `session_id` 추가 예정).

## 스크립트

| 파일 | 하는 일 |
| --- | --- |
| `split.py` | 질문을 튜닝 82 / 시험 28로 나눔. 같은 (파일, 쪽)이 겹치는 질문은 같은 쪽. 결과는 id만 `splits.json`에 |
| `collect.py` | 튜닝용 질문에 v1 · v2 답변을 **한 번만** 받아 `data/korag-results/answers-tune.jsonl`에 저장 |
| `evaluate.py` | 검색만 단계별 hit@1 · hit@5 (LLM 안 부름) |
| `label_sheet.py` | 저장한 답변으로 사람 라벨 시트(CSV) 만들기. 2명이 나눠 붙이고 공통 16줄로 일치율 확인, 버전은 숨김. 결과 `data/korag-results/labels/` |
| `label_page.py` | 라벨 시트를 웹페이지(`라벨_A.html`, `라벨_B.html`)로. 버튼으로 고르고 자동 저장, "CSV로 저장"하면 `라벨_A_결과.csv`가 내려받아짐. 인터넷 없이 열림 |

참고: 첫 수집(12/2)에서 응답 시간 중앙값은 v1 1.0초, v2 49.8초 (CPU에서 리랭커가 후보 20개를 다시 읽느라 느림. 수집 중 다른 작업과 CPU를 나눠 씀).

## 지킬 것

- **답변은 저장한 걸 써요.** Gemini flash-lite는 temperature를 무시해서 같은 질문에도 답이 달라요. MARKER 버전끼리(m0, m1, m1+Jev …) 비교할 때는 `answers-tune.jsonl`을 그대로 넣어요.
- V를 비교할 때는 채점기를 고정하고, M을 비교할 때는 답변을 고정해요.
- **시험용(test)은 설정을 다 확정한 뒤 한꺼번에만** 열어요. 28개라 한 문항이 약 3.6%p라서 `21/28`처럼 건수도 같이 적어요.
- 질문 · 답변 데이터는 커밋하지 않아요 (`data/`는 git 제외).
