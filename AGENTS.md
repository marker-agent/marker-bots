# AGENTS.md

이 레포에서 일하는 AI 코딩 도구를 위한 안내예요. **지금 규칙만 짧게** 적어요. 이유와 옛 기록은 marker 레포 문서에, 봇별 설명과 실험 결과는 봇 폴더 README에 둬요.

## 이 레포는

**MARKER가 검사할 챗봇**을 두는 곳이에요. MARKER 본체는 [marker-agent/marker](https://github.com/marker-agent/marker)에 있어요.

| 폴더 | 내용 |
| --- | --- |
| `v-<기능>-<번호>/` | 일부러 서로 다르게 만든 기능별 봇 6개 |
| `common/` | 새 봇들이 같이 쓰는 장르 고르기(`genre.py`) · 임베딩 캐시(`embed_cache.py`), v1용 Chroma 넣기(`ingest.py` · `rag_common.py`) |
| `experiments/` · `korag-admin/` | 비교 실험 · MARKER 채점기 연습용 봇 |
| `v1-<아이디>/` · `v2-finance/` | 예전 봇. 저장해 둔 답만 써요 |

## 일에 맞는 문서만 읽기

| 할 일 | 먼저 읽을 것 |
| --- | --- |
| 봇 하나 고치기 | 그 봇 폴더의 `README.md`만 (다른 봇 README는 안 읽어도 돼요) |
| 문서 받기 · 주차별 장르 · `/chat` 모양 | [README.md](README.md) |
| 봇 목록 · 특징 번호 | marker [bots.md](https://github.com/marker-agent/marker/blob/dev/docs/bots.md) |
| 봇을 왜 이렇게 만드는지 | marker [decisions.md](https://github.com/marker-agent/marker/blob/dev/docs/decisions.md) "개발 방식" |
| 시험지 · 봉인 규칙 | marker [evaluation.md](https://github.com/marker-agent/marker/blob/dev/docs/evaluation.md) |
| PR · 리뷰어 · Slack 글 모양 | marker [CONTRIBUTING.md](https://github.com/marker-agent/marker/blob/dev/CONTRIBUTING.md) |

## 명령

- 설치: `pip install -r requirements.txt -r <봇 폴더>/requirements.txt` (봇 폴더에 파일이 없으면 앞의 것만). 이 레포는 uv를 쓰지 않아요.
- 커밋 전: `pytest -q` (키 · DB 없이 돌아요). PR에서도 같은 검사가 통과해야 합칠 수 있어요.

## Git

- 이슈에서 시작하고, 최신 `dev`에서 브랜치를 만들어 `dev`로 PR을 보내요. `main` · `dev`에 직접 push하지 않아요.
- 커밋은 `종류: 무엇을 했는지` (`feat` `fix` `docs` `refactor` `test` `chore`). PR 본문에 `Closes #번호`.
- 승인 1개를 받으면 작성자가 Squash and merge 해요. AI는 승인하지 않아요.
- 커밋과 PR 본문에 AI 도구 서명을 넣지 않아요.
- PR을 만들면 Slack 공유 글(3줄, 맨 윗줄은 `[bots]`로 시작)을 써 줘요. 올리는 건 사람이 해요.

## 봇 만드는 규칙

- 봇마다 **서로 다르게 틀리게** 만들어요. 일부러 틀리는 곳은 고치지 않아요. 버그처럼 보이면 봇 README의 "특징"부터 확인하고 물어보세요.
- 이름은 `v-<기능>-<두 자리 번호>`. 기능은 시험할 MARKER 특징이고, 장르는 이름에 넣지 않아요. 번호는 나온 순서예요.
- 장르는 금융 · 커머스 · 교육 · 공공 4개이고 봇이 주마다 돌아가며 맡아요. `GENRE`로 고르고, 그 장르 조각만 검색해요 (아직 안 되는 봇은 README "봇마다 필요한 색인" 표).
- 답변 LLM은 봇마다 다르게 하고, 응답 `llm` 칸에 모델 이름을 꼭 적어요. **OpenAI는 봇에 최대한 쓰지 않고, 꼭 필요한 곳에만** 써요.
- 한 봇 안에서 비교할 때는 한 가지만 바꾸고 같은 시험지로 봐요. 다른 봇끼리 점수를 비교하지 않아요.
- 봇마다 `POST /chat`, Streamlit 확인 화면, README(LLM · 특징 · 바뀐 점 3줄 + 실행 방법)를 둬요.

## 문서 · 조각 형식 (모든 봇이 같게)

- 문서는 비공개 HF `marker-agent/marker-rag-dec2026-<장르>`만 색인해요. 다른 문서를 넣으면 채점할 수 없어요. 법률 문서는 넣지 않아요.
- `documents.csv`의 `rag_exclude_pages` 쪽은 색인하지 않아요 (질문 · 답이 그대로 실려 있어요).
- `source`는 `documents.csv`의 `file_name` 그대로, `page`는 PDF 첫 장이 1이에요. 시험지 `gold_source` · `gold_pages`와 같은 기준이에요.
- `chunk_id`는 `<문서>-p<쪽>-c<순서>` (예: `PUB-D08` 23쪽 첫 조각 → `pub08-p23-c1`). OCR로 읽은 조각은 `c` 대신 `o`. 조각은 쪽을 넘지 않고, 순서는 쪽마다 1부터예요.
- 근거를 맞춰 볼 때는 `chunk_id` 말고 `(source, page)`로 비교해요.

## 먼저 물어보기

- `common/`, 조각 형식, `/chat` 모양, 이 파일을 바꿀 때는 팀에 먼저 말하고 리뷰어를 지정해요.
- 남의 봇 폴더를 고칠 때는 만든 사람을 리뷰어로 지정해요. 남의 `v1-<아이디>/`는 고치지 않아요.

## 비밀값 · 데이터

- 키는 `.env`에만. 새 키는 `.env.example`에 이름만 추가해요.
- PDF · 질문 · 답 · 색인은 커밋하지 않아요 (`data/`, `.chroma/`).
- 봉인 시험지는 조영동만 보관해요. 찾거나 열려고 하지 말고, LangSmith 등 밖으로 올리지 않아요.
