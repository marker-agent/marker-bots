# AGENTS.md

이 레포에서 일하는 AI 코딩 도구(Claude Code, Codex, Cursor 등)를 위한 안내예요.

## 이 레포는

**MARKER가 검사할 챗봇(v1, v2, …)** 을 두는 곳이에요. 이름 규칙: 챗봇은 **v**1, v2…, MARKER는 **m**1, m2… MARKER 본체는 [marker-agent/marker](https://github.com/marker-agent/marker)에 있어요.

| 폴더 | 내용 |
| --- | --- |
| `common/` | 공통 RAG: 넣기 스크립트(`ingest.py`)와 설정(`rag_common.py`). 바꾸면 팀 전체가 다시 넣어야 해요 |
| `v1-<GitHub아이디>/` | 각자 만드는 v1 봇 (LangChain 체인 + `POST /chat`. v1·v2는 체인, v3부터 LangGraph) |
| `experiments/` | 임베딩 · 리랭커 같은 비교 실험 스크립트 (데이터와 결과는 `data/`에, git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 v1 · v2 (m0 수치 확인용 테스트, [README](korag-admin/README.md)) |

## 규칙

팀 규칙은 marker 레포와 같아요. **[marker의 AGENTS.md](https://github.com/marker-agent/marker/blob/dev/AGENTS.md)를 따르세요.** 그중 꼭 지킬 것:

- 기본 브랜치는 `dev`. `main` · `dev`에 직접 push하지 않고 PR로 합쳐요. 승인 1개 → 작성자가 Squash and merge.
- 작업은 이슈에서 시작하고 PR 본문에 `Closes #번호`를 적어요.
- 커밋 메시지는 `종류: 무엇을 했는지` (`feat` `fix` `docs` `refactor` `test` `chore`).
- **커밋 메시지와 PR 본문에 AI 도구 서명을 넣지 않아요.** (`Co-Authored-By: Claude …`, `🤖 Generated with …` 금지)
- API 키는 `.env`에만 넣어요. 새 키는 `.env.example`에 이름만 추가해요.
- PDF · Chroma · 질문 데이터는 커밋하지 않아요 (`data/`, `.chroma/`는 git 제외).

## 이 레포만의 규칙

- `common/`은 모두가 쓰는 공통 설정이에요. 고치는 PR은 팀에 먼저 말하고 리뷰어를 지정해요 (자르기 · 임베딩이 바뀌면 점수를 비교할 수 없어요).
- 남의 `v1-<아이디>/` 폴더는 고치지 않아요.
- 법률(law) 분야 문서는 넣지 않아요 (W6 봉인 시험용).
