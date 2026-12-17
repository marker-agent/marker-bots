# 표 봇 문서 색인 (v-table-01, 예전 이름 v-commerce-01)

> 시험하는 MARKER 특징: **3 표 · 그림** (m3.1 표 · 이미지 읽기). 문서는 커머스 장르. 이름은 #93 규칙 `v-<기능>-<두 자리 번호>`를 따라요.

표 봇 **v-table-01 (C "표 못 읽음")** 이 쓸 문서 색인이에요. 이 폴더에는 아직 **색인 · 검색 확인만** 있어요.
답하는 봇(LLM · `POST /chat` · Streamlit)은 봇 담당이 여기에 만들어요.

## 표를 따로 표시해요

표는 PDF 글자층에 있어서 pypdf도 글자는 읽어요. 다만 **어디가 표인지 모르고** 행 · 열을 풀어 버려요.
그래서 PyMuPDF `find_tables`로 표를 찾아 **따로 조각**으로 떼고, DB `chatbot.chunk.chunk_type`에 `'표'`로 적어요.
봇은 `chunk_type`으로 표 조각만 골라 빼거나 흐트러뜨려서 "표 못 읽음"을 일부러 만들 수 있어요.

| | 버전 1 (pypdf 글자만) | **버전 2 (지금)** |
| --- | --- | --- |
| 읽기 | pypdf | PyMuPDF (표는 `find_tables`) |
| 표 | 줄글로 풀림. 예: 별표 2 '동물사료'는 분쟁 유형 6개가 먼저, 해결 기준 6개가 따로 나옴 | 마크다운 표 (`\|분쟁 유형\|해결 기준\|비고\|`), 같은 행의 칸이 붙어 있음 |
| `chunk_type` | 모두 `'문단'` | 표 밖 글 `'문단'`, 표 `'표'` |
| `chunk_version` | 1 (DB에 그대로 둠) | **2** |

- 표 조각 id도 팀 규칙대로 `c`예요 (`com15-p2-c3`). 표인지는 id가 아니라 `chunk_type`으로 봐요. id 규칙(`c` 글자 · `o` OCR)은 그대로예요.
- 버전 1 조각도 DB에 남겨 뒀어요. 봇에서 `chunk_version = 1`로 읽으면 "표가 풀린 글"을 쓸 수 있어요.
- DB `bot` 값은 `v-table-01`이에요 (버전 1 · 2 모두). 예전 이름 `v-commerce-01` 행은 이 PR이 합쳐지면 지워요.

## 설정

| 항목 | 값 |
| --- | --- |
| 문서 | HF `marker-agent/marker-rag-dec2026-commerce` 16개 PDF (COM-D01~14 생활법령 + **D15 · D16 소비자분쟁해결기준 별표 2 · 3**, 12/16 추가) |
| 표 찾기 | PyMuPDF `find_tables`, 2행 · 2열 이상. 목차 점선 · 빈 줄바꿈 칸 · `Col2` 같은 빈 머리 칸 이름은 지움 |
| 표 밖 글 | PyMuPDF 글 덩어리 중 절반 넘게 표 안인 것은 뺌. 머리말 · 꼬리말 지움 (5쪽 미만 문서는 안 지움, 3쪽짜리 D16 내용 줄이 지워져서) |
| 자르기 | 글은 800자 · 겹침 100. 표는 **행 중간에서 자르지 않고** 조각마다 머리 행을 붙임 (한 행이 800자를 넘으면 그 행만 한 조각). 쪽을 넘지 않음. 같은 쪽 안의 똑같은 조각은 하나만 |
| 조각 수 | **1,705** (문단 1,312 · 표 393) |
| 임베딩 | `nlpai-lab/KURE-v1` (1024차원, 8192토큰까지 읽어서 긴 표 조각도 안 잘림) → Postgres `chatbot.chunk` (`bot=v-table-01`, `chunk_version=2`) |
| OCR | 안 함. 글자 100자 미만 쪽은 24개인데 14개가 표지이고, 튜닝 시험지 정답 쪽과 안 겹쳐요 |
| 조각 id | `com15-p23-c1` (팀 조각 형식) |

## 실행

레포 맨 위에서 (`.env`에 `DATABASE_URL`):

```bash
pip install -r requirements.txt -r v-table-01/requirements-index.txt   # PyMuPDF(AGPL-3.0)는 색인 전용 파일에
hf download marker-agent/marker-rag-dec2026-commerce --repo-type dataset --local-dir data/hf/marker-rag-dec2026-commerce
python v-table-01/ingest.py --dry-run   # DB에 안 넣고 조각만 data/chunks/v-table-01.jsonl로 (약 5분, 표 찾기)
python v-table-01/ingest.py             # 임베딩 + DB (이 봇 · 이 버전 조각만 지우고 다시)
python v-table-01/check.py              # 튜닝 시험지로 검색 적중 (LLM 없이)
```

- 임베딩은 `data/chunks/v-table-01.vec.jsonl`에 32조각마다 저장해서, 멈춰도 다시 돌리면 이어서 해요. 글이 같은 조각은 다시 계산하지 않아요.
- CPU(4스레드)로 버전 1 1,606조각에 약 51분, 버전 2는 표 찾기 약 5분 + 새 임베딩 1,123조각에 약 40분 걸렸어요.

## 봇에서 쓰는 법

```sql
-- 이 봇 조각 (버전 2)
select id, source, page, content, chunk_type from chatbot.chunk
where bot = 'v-table-01' and chunk_version = 2 and embed_model = 'nlpai-lab/KURE-v1';
-- 표 조각만 빼기
... and chunk_type <> '표'
```

`retrieval.py`의 `PgStore`(`similar` · `search`)를 그대로 가져다 써도 돼요.

## 색인 확인

튜닝 시험지 커머스 (정답 쪽이 있는 36문항), KURE 벡터 검색만 (`check.py`, LLM 없이):

| 버전 | 조각 | hit@1 | hit@3 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: | ---: |
| 1 (pypdf 글자만) | 1,606 | 39% | 58% | 72% | 89% |
| **2 (표 따로)** | **1,705** | 36% | **61%** | **75%** | **94%** |

- 정답 쪽 34개가 모두 조각에 들어 있어요.
- 위 5개 안에서 정답 쪽을 **표 조각**으로 맞힌 문항은 3개예요. 지금 튜닝 시험지에는 별표 2 · 3(D15 · D16) 문항이 없어서, 표를 빼거나 흐트러뜨렸을 때의 차이는 아직 크게 안 나요.
- 별표 2(D15)는 134쪽 중 거의 모든 쪽이 표예요. 표 조각을 통째로 빼면 별표 2가 거의 사라져요.

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 문서 위치 · 버전 · 자르기 · 표 기준 |
| `textprep.py` | 머리말 지우기 · 조각 id · 표 다듬기(`clean_table`) · 표 자르기(`split_table`) (키 · 라이브러리 없이 테스트) |
| `ingest.py` | PDF → 표 · 글 조각 → 임베딩(캐시) → DB |
| `retrieval.py` | KURE 임베딩 · `chatbot.chunk` 읽고 쓰기 |
| `check.py` | 튜닝 시험지로 hit@1 · 3 · 5 · 10과 문서별 · 표 조각 적중 |
