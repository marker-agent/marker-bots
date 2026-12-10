# AGENTS.md

이 레포에서 일하는 AI 코딩 도구(Claude Code, Codex, Cursor 등)를 위한 안내예요.

## 이 레포는

**MARKER가 검사할 챗봇(v1, v2, …)** 을 두는 곳이에요. 이름 규칙: 챗봇은 **v**1, v2…, MARKER는 **m**1, m2… MARKER 본체는 [marker-agent/marker](https://github.com/marker-agent/marker)에 있어요.

| 폴더 | 내용 |
| --- | --- |
| `common/` | 공통 RAG: 넣기 스크립트(`ingest.py`)와 설정(`rag_common.py`). 바꾸면 팀 전체가 다시 넣어야 해요 |
| `v1-<GitHub아이디>/` | 각자 만드는 v1 봇 (LangChain 체인 + `POST /chat`. v1~v4는 체인, v5부터 LangGraph) |
| `experiments/` | 임베딩 · 리랭커 같은 비교 실험 스크립트 (데이터와 결과는 `data/`에, git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 v1 · v2 (m0 수치 확인용 테스트, [README](korag-admin/README.md)) |

## 규칙

팀 규칙은 marker 레포와 같아요. **[marker의 AGENTS.md](https://github.com/marker-agent/marker/blob/dev/AGENTS.md)를 따르세요.** 그중 꼭 지킬 것:

- 기본 브랜치는 `dev`. `main` · `dev`에 직접 push하지 않고 PR로 합쳐요. 승인 1개 → 작성자가 Squash and merge.
- 작업은 이슈에서 시작하고 PR 본문에 `Closes #번호`를 적어요.
- 커밋 메시지는 `종류: 무엇을 했는지` (`feat` `fix` `docs` `refactor` `test` `chore`).
- **커밋 메시지와 PR 본문에 AI 도구 서명을 넣지 않아요.** (`Co-Authored-By: Claude …`, `🤖 Generated with …` 금지)
- **PR을 올릴 때마다 Slack 공유 글을 3줄 이내로 같이 써요** (12/10). PR 본문을 길게 옮기지 않아요. AI 도구는 PR을 만든 뒤 아래 모양의 글을 써 주고, Slack에는 사람이 올려요.
  1. 무엇을 했는지 + PR 링크
  2. 왜 했는지 또는 바뀐 점 (점수가 있으면 숫자)
  3. 리뷰어 멘션 + 봐 줄 곳
- API 키는 `.env`에만 넣어요. 새 키는 `.env.example`에 이름만 추가해요.
- PDF · Chroma · 질문 데이터는 커밋하지 않아요 (`data/`, `.chroma/`는 git 제외).
- PR마다 GitHub Actions(`test`)가 `tests/`를 돌려요 (`pytest -q`, 키 · Chroma 없이 문법 · 봇마다 `POST /chat` · 키 유출만 봄). **통과해야 `dev` · `main`에 합칠 수 있어요.**

## 버전 규칙 (12/4, 12/7 바뀜)

자세한 건 marker 레포 [`docs/team-context.md`](https://github.com/marker-agent/marker/blob/dev/docs/team-context.md) "개발 방식"과 노션 "버전 계단 (v · m)" 페이지예요.

- **버전마다 한 가지만 바꿔요.** 큰 버전: ① v1 벡터 검색 1개 → ② 검색 v2 BM25 키워드 검색 → v3 + KURE-v1 임베딩 하이브리드 → v4 + 리랭커 → ③ 답변 태도 v5 모르면 모른다 (LangGraph 시작) → v6 근거 번호 → ④ 되묻기 · 문서 읽기 v7 되묻기 → v8 표 · 이미지 → v9 질문 쪼개기
- **소수점은 그 버전에서 바꾼 기능에 꼭 필요한 고침만** 붙여요 (12/7). 예: v2 BM25 토큰화가 깨졌으면 v2.1로 고침. 기능과 상관없는 개선(답 말투 · 길이 등)은 소수점으로 넣지 않아요 (30문항 흔들림보다 작아서 하나씩 재도 알 수 없어요).
- **버전 이름은 `v<번호>-<장르>`** (12/5, 예: `v1-finance`, `v1.2-finance`, `v2-public`). 장르는 영어 소문자로 문서 metadata `domain`과 같게. 봇 이름은 버전에 넣지 않고 따로 적어요. 폴더(`v1-<아이디>/`)는 나중에 정리해요.
- **v1은 고정이에요** (12/7). 예전 v1.1~v1.3 세 줄(답부터 짧게 · 숫자 그대로 옮기기 · 묻는 것만 답하기)은 v1 기능(벡터 검색)과 상관없어서 W3 v5 · v6에서 다뤄요.
- **답변 LLM은 v2부터 모든 봇 같은 것**: 로컬 Gemma (Ollama `gemma4:e2b`), `temperature 0`, 답 파일 `llm` 칸에 모델 이름. 바꿀 땐 앞 버전까지 전부 다시 돌려요. 유료 API 비교는 최종 버전에서 한 번만.
- **봇마다 Streamlit 확인 화면** (질문 · 답 · 검색 근거 · 유사도 · 버전 선택). 개발 확인용이에요.
- v7 되묻기는 거절 관문보다 먼저 돌아야 해요 (먼저 거절하면 되묻지 못해요). v8은 표 · 이미지 두 가지를 같이 바꾸는 예외라 표 문항 · 이미지 문항 점수를 나눠 보고, 하나씩만 켠 실행도 같이 돌려요.
- **뒤 버전 기술은 미리 넣지 않아요.** "자료에 없으면 일반 지식으로 답하지 않기" · "근거 없으면 자료에 없다" · 지어내지 않기 같은 거절 규칙은 **v5**에서 해요 (v1에서 넣으면 v5 효과가 안 보여요). 검색 개선은 v2~v4.
- **비교**: 금융 공통 30으로 앞 버전과 나란히 재요. 답변 모델은 고정 (v1 `gemini-3.5-flash-lite`, v2부터 `gemma4:e2b`). 메인 지표는 **틀린 답 비율** (지어내는 것보다 거절이 나아요).
- 봉인 시험지는 매주 1개를 조영동이 따로 보관하고 총점만 공유해요.

## 이 레포만의 규칙

- `common/`은 모두가 쓰는 공통 설정이에요. 고치는 PR은 팀에 먼저 말하고 리뷰어를 지정해요 (자르기 · 임베딩이 바뀌면 점수를 비교할 수 없어요).
- 남의 `v1-<아이디>/` 폴더는 고치지 않아요.
- 법률(law) 분야 문서는 넣지 않아요 (W6 생활법령 중간 평가용). 최종 봉인 시험은 외계인 이민국 봇(`v9-alien`)이에요 (12/7).
