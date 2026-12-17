# AGENTS.md

이 레포에서 일하는 AI 코딩 도구(Claude Code, Codex, Cursor 등)를 위한 안내예요.

## 이 레포는

**MARKER가 검사할 챗봇**을 두는 곳이에요. 새 봇은 일부러 틀리게 만든 기능별로 만들어요. 이름 규칙: 챗봇은 **v**1, v2…, MARKER는 **m**1, m2… MARKER 본체는 [marker-agent/marker](https://github.com/marker-agent/marker)에 있어요.

| 폴더 | 내용 |
| --- | --- |
| `v-<기능>-<번호>/` | 일부러 틀리게 만든 기능별 봇 (예: `v-numeric-01/`). `v2-finance/`는 예전 이름 |
| `common/` | 공통 RAG: 넣기 스크립트(`ingest.py`)와 설정(`rag_common.py`). 이걸 쓰는 봇은 바꾸면 다시 넣어야 해요 |
| `experiments/` | 비교 실험: 임베딩 · 리랭커 · 표 · 이미지 글자 뽑기 (데이터와 결과는 `data/`에, git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 (MARKER 채점기 연습용, [README](korag-admin/README.md)) |
| `v1-<GitHub아이디>/` | 은퇴한 v1 봇 (저장해 둔 답만 계속 씀) |

## 규칙

팀 규칙은 marker 레포와 같아요. **[marker의 AGENTS.md](https://github.com/marker-agent/marker/blob/dev/AGENTS.md)를 따르세요.** 그중 꼭 지킬 것:

- 기본 브랜치는 `dev`. `main` · `dev`에 직접 push하지 않고 PR로 합쳐요. 승인 1개 → 작성자가 Squash and merge.
- 작업은 이슈에서 시작하고 PR 본문에 `Closes #번호`를 적어요.
- 커밋 메시지는 `종류: 무엇을 했는지` (`feat` `fix` `docs` `refactor` `test` `chore`).
- **커밋 메시지와 PR 본문에 AI 도구 서명을 넣지 않아요.** (`Co-Authored-By: Claude …`, `🤖 Generated with …` 금지)
- **PR을 올릴 때마다 Slack 공유 글을 3줄 이내로 같이 써요**. PR 본문을 길게 옮기지 않아요. AI 도구는 PR을 만든 뒤 아래 모양의 글을 써 주고, Slack에는 사람이 올려요.
  - 맨 윗줄에는 아래처럼 레포 · 이름 · PR 링크 · 상태(올림 / 업데이트 / 합침) · 날짜를 적어요 (3줄에 안 들어가요).
    `[bots] 이름 [#51](https://github.com/marker-agent/marker-bots/pull/51) 업데이트 (12/8 오후)`
  1. 무엇을 했는지
  2. 왜 했는지 또는 바뀐 점 (점수가 있으면 숫자)
  3. 리뷰어 멘션 + 봐 줄 곳
- API 키는 `.env`에만 넣어요. 새 키는 `.env.example`에 이름만 추가해요.
- PDF · Chroma · 질문 데이터는 커밋하지 않아요 (`data/`, `.chroma/`는 git 제외).
- PR마다 GitHub Actions(`test`)가 `tests/`를 돌려요 (`pytest -q`, 키 · Chroma 없이 문법 · 봇마다 `POST /chat` · 키 유출만 봄). **통과해야 `dev` · `main`에 합칠 수 있어요.**

## 봇 만드는 규칙

자세한 건 marker 레포 [`docs/team-context.md`](https://github.com/marker-agent/marker/blob/dev/docs/team-context.md) "개발 방식"이 기준이에요. **v1 → v9로 기능을 하나씩 쌓던 계획은 접었어요.**

- **장르 4개: 금융 · 커머스 · 교육 · 공공(행정).** 한 장르에 봇이 여러 개일 수 있어요.
- **봇마다 일부러 다르게 만들어요.** 성능 · 답변 방식 · 기능이 서로 달라야 틀리는 모양도 다양해져서 MARKER를 제대로 시험할 수 있어요. 점수가 높은 봇보다 **서로 다르게 틀리는 봇**이 필요해요.
- **답변 LLM도 봇마다 달라요.** 답 파일 `llm` 칸에 모델 이름을 꼭 적어요. OpenAI 팀 크레딧은 MARKER 전용이라 봇에는 쓰지 않아요.
- 4개 장르의 봇을 합치면 **모른다고 말하기 · 되묻기 · 근거 번호 · 표 읽기**가 한 번씩은 나와야 해요. MARKER의 꼬리질문을 시험하려면 **앞말을 기억하는 봇**도 하나 이상 필요해요.
- 봇의 표 · 이미지(OCR · VLM) 작업은 MARKER의 표 · 이미지 읽기가 나올 때쯤 같이 해요.
- **봇 이름은 `v-<기능>-<두 자리 번호>`** (12/17). 기능은 그 봇이 **일부러 틀리게 만든 MARKER 특징**을 영어 소문자 한 단어로 써요. 기능이 둘 이상이면 원인이 되는 기능으로 짓고, 나머지는 README 첫 줄에 적어요. 장르는 이름에 넣지 않아요. **번호는 그 기능에서 나온 순서**이고, 크다고 더 좋은 봇이 아니에요. 예전 이름(`v1-<아이디>`, `v2-finance`)은 그대로 둬요.

  | 이름 | 특징 (번호) | 예전 이름 (12/15) |
  | --- | --- | --- |
  | `v-supreme-01` | 모범생 기준 + 7 앞 대화 기억 | v-public-01 (그 전 v-public-temp1) |
  | `v-numeric-01` | 1 숫자 · 조건 | v-public-02 (그 전 v-public-temp2) |
  | `v-verbose-01` | 6 긴 답 · 여러 주장 + 2 근거 | v-education-01 |
  | `v-table-01` | 3 표 · 그림 | v-commerce-01 |
  | `v-overconfident-01` | 4 모른다 + 5 되묻기 | (계획) |
  | `v-paraphrase-01` | 8 정밀도 (헛경보) | (계획) |
- 한 봇 안에서 전후를 비교할 때는 **한 가지만** 바꾸고 같은 시험지로 봐요. LLM · 문서 · 기능이 다른 봇끼리 점수를 비교해 "이 기술 덕분"이라고 말하지 않아요.
- **문서는 `marker-agent/marker-rag-dec2026-<장르>`** (비공개 HF)를 색인해요. 시험지를 이 문서로 만들어서, 다른 문서를 넣으면 채점할 수 없어요.
- **조각 형식은 모든 봇이 같게 해요** (12/14). 자르는 방법은 봇마다 달라도 근거 칸의 모양은 같아야 MARKER가 비교할 수 있어요.
  - `source`는 `documents.csv`의 `file_name` 그대로 (예: `PUB-D08 소음ㆍ진동.pdf`), `page`는 PDF 뷰어 기준으로 첫 장이 1이에요. 시험지 `gold_source` · `gold_pages`와 같은 기준이에요.
  - `chunk_id`는 `<문서>-p<쪽>-c<순서>` (예: `pub08-p23-c1`). `<문서>`는 `doc_id`를 소문자로 바꾸고 `-d`를 뺀 것 (`PUB-D08` → `pub08`, `EDU-D06` → `edu06`). 조각은 쪽을 넘지 않고, 순서는 쪽마다 1부터, OCR로 읽은 조각은 `c` 대신 `o` (`pub08-p23-o1`).
  - `documents.csv`의 `rag_exclude_pages` 쪽(교육 공식 Q&A)은 색인하지 않아요. 질문 · 답이 그대로 실려 있어요.
  - 근거를 맞춰 볼 때는 봇마다 다른 `chunk_id` 말고 `(source, page)`로 비교해요.
- 튜닝용 시험지는 비공개 HF `marker-agent/marker-exam-tuning`에 있어요. 봉인 시험지는 조영동만 보관하고, 새 MARKER 버전(m)이 나올 때 채점해 총점만 공유해요.
- **봇마다 Streamlit 확인 화면** (질문 · 답 · 검색 근거 · 유사도 · 버전 선택). 개발 확인용이에요.
- v1 봇은 은퇴했어요. 저장해 둔 답은 MARKER 성장 그래프의 첫 점으로 계속 써요.
- 봇 개수 · 봇마다 쓸 LLM과 특징 · 날짜는 유능한 · 장건웅 · 문건후가 정해요 (아직 안 정함).

## 이 레포만의 규칙

- `common/`은 모두가 쓰는 공통 설정이에요. 고치는 PR은 팀에 먼저 말하고 리뷰어를 지정해요 (자르기 · 임베딩이 바뀌면 점수를 비교할 수 없어요).
- 남의 `v1-<아이디>/` 폴더는 고치지 않아요.
- **W6 중간 평가는 조영동이 만드는 처음 보는 장르**예요. 무슨 장르인지는 미리 알리지 않아요. 최종 봉인 시험은 외계인 이민국 문서로 해요. 그 문서로 답할 봇은 아직 안 정했어요.
- **법률(law) 문서는 봇에 넣지 않아요.** MARKER의 기본 RAG로만 써요.
