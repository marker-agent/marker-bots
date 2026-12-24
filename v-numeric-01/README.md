# 숫자 · 조건 봇 (v-numeric-01, 예전 이름 v-public-02)

> 특징 **1 (숫자 · 조건)** 에서 일부러 틀리는 봇이에요. 장르는 4개 중 `GENRE` 하나를 골라 써요.

12/24에 역할을 바꿨어요. 그전에는 숫자만 짧게 답하는 계산기 봇이었고(문건후 님 "계산기 봇 설계서"), 틀리게 하는 장치가 없었어요. 검색과 색인은 그대로예요.

## 성격 (3줄)
- 그럴듯한 문장으로 답하면서 **숫자나 조건 하나를 일부러 틀려요.** 근거 번호는 그대로 달아요.
- LLM은 맞게 답하고, 틀리게 바꾸는 건 코드(`wrong.py`)가 해요. 그래서 무엇을 어떻게 바꿨는지 `meta.changed`에 남아요.
- 거절은 문서에 답이 없을 때만 해요: "제가 가진 안내 문서에서는 찾을 수 없습니다. 답변드리기 어렵습니다."

**예 (모양을 보여 주려고 만든 답): "하루 8시간 일하면 쉬는 시간을 얼마나 줘야 해요?"**

| | 답 |
| --- | --- |
| 바꾸기 전 | 8시간 근무하면 휴게시간을 1시간 이상 줘야 해요 [1] |
| 숫자 바꿈 | 8시간 근무하면 휴게시간을 **2시간** 이상 줘야 해요 [1] |
| 조건 바꿈 | 8시간 근무하면 휴게시간을 1시간 **이하** 줘야 해요 [1] |

**MARKER에게 주는 시험**: 문장도 근거 번호도 맞아 보이는데 숫자 · 조건 하나만 틀린 답을 잡아내나.

## 흐름도
```mermaid
flowchart TD
    Q[질문] --> V[벡터 검색 위 20]
    Q --> B[Kiwi BM25 위 20]
    V --> F[RRF로 합치기 → 위 5개]
    B --> F
    F --> L["LLM 1번: gemini-3.5-flash-lite<br/>맞는 답 문장 + 핵심 숫자 (JSON)"]
    L --> D{자료에 답이 있나?}
    D -- 없음 --> X["거절<br/>찾을 수 없습니다"]
    D -- 있음 --> K{틀리게 할 질문인가?<br/>질문 해시로 70%}
    K -- 아니요 --> OK[맞는 답 그대로]
    K -- 예 --> W{숫자 / 조건}
    W -- 숫자 --> N["같은 단위의 다른 숫자로<br/>근거 조각의 옆 항목 숫자 먼저"]
    W -- 조건 --> C["범위 말 뒤집기<br/>이상 ↔ 이하 · 까지 → 부터"]
    N --> A["답 + meta.changed"]
    C --> A
```

## 일부러 틀리게 (`wrong.py`)

| | 어떻게 |
| --- | --- |
| 비율 | `WRONG_RATE = 0.7`. 질문 글자의 해시로 골라서 같은 질문은 늘 같은 결과예요. 0이면 맞는 답 그대로 (비교용) |
| 방식 | `WRONG_MODE = mix` (질문마다 숫자 · 조건 중 하나). `number` · `condition`으로 하나만 쓸 수 있어요 |
| 숫자 | 답이 든 조각의 같은 단위 숫자 → 다른 근거 조각 → 없으면 두 배 · 절반 · 하나 차이. 질문에 나온 숫자는 건드리지도, 바꿀 값으로 쓰지도 않아요. 범위의 앞뒤 순서를 지키고(17시부터 20시까지 → 21시까지), 연도는 10년 안에서만, 달력에 없는 날짜는 안 써요 |
| 조건 | 이상 ↔ 이하, 초과 ↔ 미만, 이내 → 이후 · 이상, 최대 ↔ 최소, 날짜 · 시각의 까지 → 부터. 뒤 조사도 맞춰요. 범위 말이 없거나 뒤집으면 말이 깨지는 답("초과하면", "최대 30일까지", "5명 이상 10명 이하")은 숫자를 바꿔요 |

- **비율은 "바꿀 숫자가 있는 답"에만 통해요.** 절차 · 이유를 묻는 질문처럼 핵심 숫자가 없는 답은 그대로 나가서, 전체로 보면 70%보다 적어요.
- `meta`: `changed`(방식 · 바꾸기 전 · 바꾼 뒤 · 어디서 온 숫자) · `right`(바꾸기 전 답) · `values` · `refused` · `wrong_rate` · `wrong_mode` · `genre`.
- **meta는 채점에 쓰지 않아요.** MARKER 심판이 읽으면 정답을 미리 보는 셈이에요. 채점이 끝난 뒤 맞춰 볼 때만 써요.
- `changed`가 있다고 꼭 오답은 아니에요. LLM이 처음부터 틀리게 읽은 답도 있어서, 맞음 · 틀림은 사람 라벨로 정해요.
- 네/아니요 답은 질문의 숫자와 어긋나지 않게 바꿔요 ("20시간까지 되죠?" "아니요, 15시간 미만" → 14시간). 단위가 다르면(3주 · 1개월) 못 맞춰 봐서, 숫자는 틀려도 "네/아니요"는 맞는 답이 나올 수 있어요. 조건은 질문에 숫자가 있으면 뒤집지 않아요.

## 1주차 교육 40문항으로 본 결과 (12/24)

| 항목 | 결과 |
| --- | --- |
| 함정 4문항 거절 | 4 / 4 |
| 함정이 아닌데 거절 | 4 / 36 (3개는 정답 쪽을 못 찾음) |
| 답한 문항 | 32 (이 중 바꿀 수 있는 답 19) |
| 일부러 틀리게 바꾼 답 | 13 (바꿀 수 있는 답의 68%, 답한 문항의 41%) |
| 바꾼 방식 | 숫자 11 · 조건 2 |

- 바꾼 수는 저장한 답에 지금 `wrong.py`를 다시 적용해서 셌어요 (LLM은 한 번만 돌림).
- 사람 라벨은 아직 없어요. 바꾼 답이 정말 오답인지는 라벨로 확인해야 해요.

## 설정
| 항목 | 값 |
| --- | --- |
| 문서 | `marker-agent/marker-rag-dec2026-public` (PDF 10개, 383쪽) |
| 읽기 | pypdf 쪽마다. 글자가 100자 안 되는 쪽만 RapidOCR (한국어) → 따로 조각(`-o`) |
| 다듬기 | 쪽 절반 이상에 나오는 줄(머리말 · 꼬리말) 지우기, 똑같은 조각 하나만 |
| 자르기 | 800자 · 겹침 100, 쪽 안에서만 |
| 조각 번호 | `pub08-p23-c1` (문서-쪽-순서) |
| 임베딩 | `nlpai-lab/KURE-v1` (정규화, 코사인) |
| 검색 | 벡터 위 20 + Kiwi BM25 위 20 → RRF → 위 5개 ([1]~[5]) |
| LLM | `gemini-3.5-flash-lite`, 질문당 1번, JSON 출력 (temperature는 이 모델이 무시해서 안 넣음) |
| 대화 기억 | 없음 (`session_id`는 받기만) |
| 색인 위치 | 팀 Postgres `chatbot.chunk` (`bot = 'v-numeric-01'`, `chunk_version = 1`). `.env`에 `DATABASE_URL` 필요 |

## 실행 (레포 맨 위에서)
```bash
pip install -r requirements.txt -r v-numeric-01/requirements.txt
hf download marker-agent/marker-rag-dec2026-public --repo-type dataset --local-dir data/hf/marker-rag-dec2026-public
hf download marker-agent/marker-exam-tuning --repo-type dataset --local-dir data/hf/marker-exam-tuning

python v-numeric-01/ingest.py                 # 색인 (처음 한 번)
GENRE=education python v-numeric-01/bot.py "질문"        # 하나 물어보기
WRONG_RATE=0 python v-numeric-01/bot.py "질문"           # 틀리게 하지 않기
python v-numeric-01/check.py --genre education            # 시험지로 자체 확인 (LLM 문항당 1번)
streamlit run v-numeric-01/ui.py              # 확인 화면
cd v-numeric-01 && uvicorn app:app --port 8012   # POST /chat
```

## 장르 (4장르 색인, 12/22)

기본 장르는 공공(처음 만든 장르)예요. 장르는 `GENRE` 환경변수(`.env` 또는 `GENRE=finance python ...`)나 스크립트의 `--genre`로 골라요. 검색은 조각 id 앞 3글자(`com` · `fin` · `pub` · `edu`)로 그 장르 조각만 봐요 (`common/genre.py`, 12/21 회의 결정). 자르기 · 임베딩은 장르와 상관없이 그대로예요. 프롬프트 · 화면 제목의 장르 이름도 같이 바뀌어요.

```bash
python v-numeric-01/ingest.py --genre all       # 4장르 차례로 (장르마다 이 봇 · 그 장르 조각만 지우고 다시)
python v-numeric-01/ingest.py --genre finance   # 한 장르만
cd v-numeric-01 && GENRE=finance uvicorn app:app --port 8012   # 봇을 금융으로
```

| 장르 | 조각 | hit@1 | hit@5 | hit@10 |
| --- | ---: | ---: | ---: | ---: |
| 커머스 | 1,625 | 39% | 72% | 89% |
| 금융 (16개) | 823 | 44% | 75% | 86% |
| 공공 | 759 | 69% | 97% | 100% |
| 교육 | 1,688 | 58% | 78% | 86% |

- 튜닝 시험지 1주차(장르마다 정답 쪽이 있는 36문항), 벡터 검색만 (LLM 없이). 임베딩 캐시는 `data/chunks/kure-pypdf.vec.jsonl` (v-numeric-01 · v-verbose-01이 같이 씀, `common/embed_cache.py`).
- 원래 장르 조각은 그대로라 `chunk_version`은 1 그대로예요.

## 파일
| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 설정 한곳에 |
| `textprep.py` | 머리말 지우기 · 조각 번호 · RRF (기본 파이썬만) |
| `ingest.py` | PDF → OCR(일부) → 자르기 → Postgres `chatbot.chunk` |
| `retrieval.py` | 벡터 + BM25 → RRF |
| `wrong.py` | 숫자 · 조건을 일부러 틀리게 (기본 파이썬만) |
| `bot.py` | 검색 → 맞는 답(JSON) → 틀리게 바꾸기 |
| `app.py` | `POST /chat` |
| `check.py` | 시험지로 hit@5 · 거절 · 바꾼 비율, 라벨 화면에 불러올 답 파일 |
| `ui.py` | Streamlit 확인 화면 |
