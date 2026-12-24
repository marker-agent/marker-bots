# marker-bots

[MARKER](https://github.com/marker-agent/marker)가 질문을 던지고 채점할 **평가 대상 챗봇**을 모아 두는 레포예요.

새 봇은 **일부러 틀리게 만든 기능별**로 만들고, 봇마다 일부러 다르게 만들어요. 규칙은 [AGENTS.md](AGENTS.md) "봇 만드는 규칙"을 보세요.

| 폴더 | 내용 |
| --- | --- |
| `v-<기능>-<번호>/` | 일부러 틀리게 만든 기능별 봇 (예: `v-numeric-01/`). `v2-finance/`는 예전 이름 |
| `common/` | 새 봇들이 같이 쓰는 장르 고르기 · 임베딩 캐시, v1 봇이 쓰던 Chroma 넣기 스크립트 |
| `experiments/` | 비교 실험: 임베딩 · 리랭커(`frony`, `korag`), 표 · 이미지 글자 뽑기(`ocr`). 데이터와 결과는 `data/`에 (git 제외) |
| `korag-admin/` | korag 행정 문서 실험 봇 (MARKER 채점기 연습용, [README](korag-admin/README.md)) |
| `v1-<GitHub아이디>/` | **은퇴한 v1 봇.** 저장해 둔 답을 MARKER 성장 그래프의 첫 점으로 쓰려고 남겨 둠. 문서 받기 · Chroma · 기준 점수는 [docs/v1.md](docs/v1.md) |

## 0. 준비 (각자 한 번)

1. 레포 받기: `git clone https://github.com/marker-agent/marker-bots.git`
2. 키는 각자 만들어 `.env`에만 넣어요. `.env.example`을 `.env`로 복사한 뒤 봇이 쓰는 키를 채워요 (예: Gemini는 [Google AI Studio](https://aistudio.google.com/apikey)에서 만들어 `GOOGLE_API_KEY=`). `.env`는 커밋하지 않아요.
   - LangSmith 기록(`LANGSMITH_TRACING=true`)을 켜면 질문 · 검색 조각 · 답이 LangSmith로 올라가요. 봉인 시험 채점 때는 `LANGSMITH_TRACING=false`로 꺼요.
3. 문서는 GitHub에 없어요. 팀 HF 조직(`marker-agent`, 비공개)에 들어와 있어야 받을 수 있어요.
   ```bash
   pip install -U "huggingface_hub[cli]"
   hf auth login
   ```
4. v1 · v2-finance 봇을 돌릴 때만: [docs/v1.md](docs/v1.md)대로 데이터를 받고 Chroma를 만들어요.

## 장르별 봇 만들기

**문서 받기** (`<장르>`는 `finance` · `commerce` · `education` · `public`):

```bash
hf download marker-agent/marker-rag-dec2026-<장르> --repo-type dataset --local-dir data/hf/marker-rag-dec2026-<장르>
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
