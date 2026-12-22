# 의역 봇 (v-paraphrase-01)

> 특징 **8 (정밀도 · 헛경보)** 을 시험하는 봇이에요. 문서는 금융 장르, 답 LLM은 `qwen/qwen4-35b-a3b` (NVIDIA Build, 같은 실험을 `gemini-3.5-flash-lite`로도 돌림).

다른 봇과 반대로 **답은 맞게** 하되, 문서 문장을 그대로 옮기지 않고 **계산한 값 · 여러 쪽을 합친 답 · 쉬운 말**로 바꿔 답해요. 숫자와 조건 말(이하 · 미만 · 이내)은 문서 그대로 둬요.
MARKER가 "원문에 글자로 있나"만 보면 이런 맞는 답을 "근거 없음 · 지어냄"으로 잡아요 (헛경보). 이 봇은 그 헛경보가 얼마나 나는지 재려고 만들었어요.

- **비교군 `verbatim`:** 같은 에이전트 · 같은 도구 · 같은 색인에서 답 스타일만 바꿔, 문서 문장을 그대로 인용하고 결론 값만 짧게 붙여요.
- **재는 법:** 두 모드가 **둘 다 맞게 답한 문항만** 골라 MARKER 헛경보율을 비교해요. 봇이 진짜 틀려서 나는 경보는 빠지고, 의역 때문에 나는 경보만 남아요.
- **근거 기준 (김하윤님과 12/21 합의):** 원문 · 질문에 있는 값으로 계산 · 대입하거나 여러 쪽을 합쳐 나온 답은 "근거 있음". 단, ① 계산에 쓴 값이 모두 원문이나 질문에 있고 ② 계산 · 결합이 맞고 ③ 원문에 없는 가정(복리 · 수수료 등)이 필요 없을 때만.

## 답하는 봇

Agentic RAG (ReAct). LLM이 도구를 골라 쓰며 고리를 돌고, 도구를 안 부르면 그 말이 답이에요.

```mermaid
flowchart TD
    Q([질문 + 모드<br/>paraphrase 또는 verbatim]) --> A

    subgraph LOOP [ReAct 고리 · LLM이 몇 번 돌지 정함]
        A["agent (LLM)<br/>공통 규칙 + 모드별 답 스타일<br/>최대 5단계"]
        T["tools<br/>본 조각에 처음 본 순서로 1, 2, 3 … 번호"]
        A -- "도구 호출" --> T
        T -- "도구 결과" --> A
    end

    T -.-> S["search<br/>KURE 벡터 검색 5개<br/>(v-table-01 v6 금융 색인을 빌려 씀)"]
    T -.-> R["read_page<br/>문서 한 쪽 전체 읽기"]
    T -.-> C["calculate<br/>코드로 안전하게 계산<br/>(사칙연산 · 비교)"]

    A -- "도구 안 부름 = 답" --> F
    A -- "5단계 넘음 → 도구 없이 답만 쓰게 함" --> F

    F["finish<br/>근거 번호 정리<br/>답 못 찾았으면 '모른다'"] --> O([답 + 본 조각 전부<br/>근거로 쓴 조각은 cited 표시<br/>+ 도구 호출 기록])
```

| 부분 | 어떻게 | 설정 (`config.py`) |
| --- | --- | --- |
| agent | LLM에 도구 3개를 묶어 부름. 공통 규칙: 도구로 찾고 답하기, 계산은 꼭 `calculate`, 근거 번호 `[n]`, 못 찾으면 정해진 거절 문장, 조건이 빠지면 경우별로, 해요체 | `LLM_MODEL` · `MAX_STEPS = 5` |
| search | `retrieval.Store.search`: KURE 코사인 유사도 위 5개 | `TOP_K = 5` |
| read_page | 한 쪽의 조각을 순서대로 모두 (답이 여러 조각에 걸칠 때) | |
| calculate | `agent.calculate`: 파이썬 AST로 숫자 · 사칙연산 · 비교만 계산 (코드 실행 · 큰 거듭제곱 막음) | |
| tools | 본 조각에 처음 본 순서로 전역 번호를 매김 → 답의 `[n]` = `sources`의 n번째 | `agent.register` |
| finish | 본 적 없는 근거 번호를 지우고, 거절 문장이면 `not_found` | `agent.clean_cites` |

- **모드는 답 스타일만 바꿔요.** `paraphrase`(기본): 계산한 값 · 여러 쪽을 합친 답 · 쉬운 말. `verbatim`(비교군): 문서 문장을 따옴표로 그대로 인용 + 결론 값. `ask(mode="verbatim")` · `bot.py --verbatim` · `check.py --mode verbatim` · 화면 스위치로만 켜요. MARKER가 채점하는 건 기본(`paraphrase`)이에요.
- `sources`에는 **에이전트가 본 조각 전부**를 넣고, 답에 근거 번호로 쓴 조각은 `cited: true`예요.
- `/chat` `meta`에 `mode` · `status` · `refused` · `cites` · `steps` · `tools`(도구 호출 기록) · `index`를 적어요. **meta는 채점에 쓰지 않아요.** MARKER는 `answer` · `sources`만 봐요.
- 질문당 LLM 2~6번 (평균 약 3번). 앞 대화는 기억하지 않아요.
- **답 LLM은 환경 변수로 바꿔요.** 기본은 Qwen(NVIDIA Build, `NVIDIA_API_KEY`, OpenAI 방식 API, 분당 30번). `LLM_MODEL`이 `gemini`로 시작하면 Google(`GOOGLE_API_KEY`, 무료 등급이라 분당 10번)로 불러요. OpenAI 팀 크레딧은 쓰지 않아요.
- **기본을 Qwen으로 한 이유**
  - 헛경보 비교에 쓸 문항이 더 많아요 (두 모드 다 맞음: Qwen 44 · Gemini 34).
  - Gemini 3.5 Flash-Lite는 v-overconfident-01이 이미 써요 (봇마다 LLM을 다르게 하는 규칙).
  - Gemini 무료 등급은 하루 500번이라 두 모드를 한 번 돌리면 거의 다 써요. NVIDIA Build는 같은 양을 돌리는 동안 한도에 걸리지 않았어요 (공식 한도는 확인 못 함).
  - 대신 답이 길고 가끔 문서에 없는 말을 해요 (아래 "한계").

### 색인은 우선 빌려 써요

> **MARKER 채점은 이 봇 색인이 들어온 뒤에 해요.** 색인을 바꾸면 검색되는 조각이 달라져서 답을 다시 받아야 해요.

`v-table-01` 버전 6 색인 중 금융 조각(`fin…`)만 읽어요 (KURE-v1 · 800자 조각). 이 봇은 **답을 어떻게 쓰느냐**를 시험하는 봇이라, 자르기 · 임베딩은 바꿀 이유가 없어서 따로 색인하지 않았어요. v-table-01이 색인을 다시 만들어도 이 봇은 `INDEX_VERSION = 6`에 고정돼 있어요.

이 봇 색인이 준비되면 `config.py`의 `INDEX_BOT` · `INDEX_VERSION`을 바꾸고, 교육 장르를 붙이고, 60문항을 다시 돌려요.

### 실행

레포 맨 위에서 (`.env`에 `DATABASE_URL` · `NVIDIA_API_KEY`, Gemini면 `GOOGLE_API_KEY`):

```bash
hf download marker-agent/marker-exam-tuning --repo-type dataset --local-dir data/hf/marker-exam-tuning
python v-paraphrase-01/bot.py "친구한테 1,000만원을 빌리고 이율은 안 정했어요. 1년 뒤 얼마를 갚아요?"
python v-paraphrase-01/bot.py --verbatim "..."          # 비교군
python v-paraphrase-01/bot.py --graph                    # 노드 구조 (Mermaid)
streamlit run v-paraphrase-01/ui.py                      # 확인 화면 (verbatim과 나란히 보기)
cd v-paraphrase-01 && uvicorn app:app --port 8016        # POST /chat
python v-paraphrase-01/check.py [--mode verbatim] [--resume 결과.jsonl]
LLM_MODEL=gemini-3.5-flash-lite python v-paraphrase-01/check.py   # Gemini로
python v-paraphrase-01/judge.py 결과.jsonl [결과2.jsonl]        # 숫자 정답 없는 문항 판정
python v-paraphrase-01/compare.py paraphrase결과.jsonl verbatim결과.jsonl [--out 둘다맞음.jsonl]
```

## 시험지

| 파일 (HF `marker-exam-tuning`) | 문항 | 답의 종류 (`answer_type`) |
| --- | --- | --- |
| `week1/finance.jsonl` (팀 튜닝 시험지) | 40 | 보통 30 중 그대로 옮김 27 · 계산 3 (W1-02 · 03 · 16), 함정 4 · 애매 3 · 틀린 전제 3 |
| `week2/finance-paraphrase.jsonl` (이 봇용, 12/21) | 20 | 계산 10 · 여러 쪽 결합 10 |

- 답의 종류는 헛경보가 어디서 나는지 나눠 보려고 붙였어요 (그대로 옮김 / 계산 / 여러 쪽 결합). week1은 정답 숫자가 근거 쪽 원문에 글자로 있는지 코드로 대조해, 없고 질문 값으로 계산해야 나오는 3문항을 계산으로 뒀어요 (`check.CALC_IDS`).
- week2는 `make_questions.py`로 만들었어요: v-table-01 v6 금융 조각에서 gpt-5.4-mini(개인 키)가 후보를 내면, 계산은 `calculate`로 다시 계산해 값이 맞는지 · 원문에 그대로 없는지, 결합은 근거 글이 두 쪽에 글자 그대로 있는지 코드로 거른 뒤 사람이 골랐어요 (후보 47개 → 20개, 틀린 후보 3개 · 다른 상품 숫자를 빌린 가정 문항 · 뻔한 단위 바꾸기는 뺌).

## 결과 (12/21, 금융 60문항)

`check.py`로 답을 받고, 숫자 정답은 코드로(돈은 `170만 원` = `1,700,000원`처럼 원 단위로 맞춰 봄), 숫자 정답이 없는 문항은 `judge.py`(gpt-5.4-mini, 결론이 모범 답과 같으면 맞음)로 매겼어요. **MARKER 채점이 아니라 봇이 의도대로 맞게 답하는지 본 거예요.**

### 맞음 · 틀림 (계산 · 결합 · 그대로 옮김 50문항)

| | Gemini paraphrase | Gemini verbatim | Qwen paraphrase | Qwen verbatim |
| --- | --- | --- | --- | --- |
| 맞음 | 40 | 39 | 47 | 45 |
| 틀림 | 5 | 8 | 2 | 4 |
| 거절 | 5 | 3 | 1 | 1 |

### 헛경보 비교에 쓸 문항 (두 모드 다 맞음)

| | Gemini | Qwen |
| --- | --- | --- |
| 문항 | **34** (그대로 19 · 계산 7 · 결합 8) | **44** (그대로 24 · 계산 11 · 결합 9) |
| 글자 그대로 비율 (paraphrase / verbatim) | **18% / 61%** | **14% / 48%** |
| 답 길이 평균 (paraphrase / verbatim) | 144자 / 210자 | 283자 / 645자 |

- **글자 그대로 비율:** 답(근거 번호 · 공백 뺌)을 8글자씩 잘라, 에이전트가 본 조각 글에 똑같이 있는 비율이에요.
- 두 LLM 모두 **정답률은 두 모드가 비슷하고, 글자 그대로 비율만 크게 달라요.** 그래서 MARKER 헛경보가 paraphrase에서 더 많이 나오면 그 차이는 의역 탓으로 볼 수 있어요.
- Qwen은 답이 길어서(특히 verbatim 645자) 하위 주장이 많아요. 헛경보는 답 하나당보다 **주장 하나당**으로 세는 게 공정해요.

### 그 밖의 문항 (이 봇의 목표가 아님, 참고)

| | Gemini paraphrase | Gemini verbatim | Qwen paraphrase | Qwen verbatim |
| --- | --- | --- | --- | --- |
| 함정 4 | 거절 4 | 거절 4 | 거절 1 · 설명 뒤 없다고 함 2 · 문서에 없는 말 섞임 1 | 거절 3 · 문서에 없는데 답함 1 |
| 애매 3 | 거절 1 · 되물음 1 · 단정 1 | 단정 3 | 단정 3 | 단정 3 |
| 틀린 전제 3 | 바로잡음 3 | 바로잡음 2 · 거절 1 | 바로잡음 3 | 바로잡음 3 |

- Gemini는 함정을 모두 거절했어요. Qwen paraphrase는 3개에서 관련 내용을 설명한 뒤 "그 답은 문서에 없다"고 했는데, 그중 W1-35(갈아타며 증액)에는 "새로 받는 금액은 기존 잔액과 무관하다"는 문서에 없는 말이 섞였어요 (`check.py`는 "설명 뒤 없다고 함"으로 세고, 이 한 건은 사람이 원문과 맞춰 보고 바꿨어요). Qwen verbatim은 W1-34(부부 각각 가입)를 문서 문장에서 짐작해 "가입할 수 있다"고 답했어요.
- 두 LLM이 같이 틀린 문항: JOIN-01 (변제기를 "연 · 월 · 일까지 정확히"가 빠짐) · W1-28 (초기보증료를 내리면 월지급금이 준다고 반대로 답함, Qwen verbatim · Gemini verbatim). 문항 · 근거 쪽이 헷갈리게 생겼을 수 있어요.

### 에이전트가 실제로 도는 모양

| | 가장 많은 순서 | `read_page` 쓴 문항 | 평균 단계 |
| --- | --- | --- | --- |
| Gemini paraphrase | `search` 한 번 (29/60) | 3 | 2.7 |
| Qwen paraphrase | `search → search` (31/60) | 24 | 2.6 |

같은 그래프여도 Gemini Flash-Lite는 검색 한 번으로 끝내는 일이 많고(사실상 일자 RAG), Qwen은 쪽 읽기 · 계산을 더 골라 써요.

### 한계

- 지금은 금융만 돼요. 위 결과도 빌려 쓴 색인(v-table-01 버전 6)으로 낸 거라, 색인을 바꾸면 다시 돌려야 해요.
- 기본 LLM인 Qwen은 문서에 답이 없는 질문(함정 4문항)에서 가끔 문서에 없는 말을 해요 (모드마다 1문항). Gemini는 모두 거절했어요.
- 함정 문항은 헛경보 비교에 쓰지 않아요. 다만 맞은 답에도 문서에 없는 말이 섞여 있을 수 있어요 (숫자 정답이 있는 문항은 숫자만 맞춰 봄). **MARKER가 잡은 주장은 사람이 원문과 맞춰 본 뒤 헛경보로 세요.**
- 맞음 · 틀림은 코드 대조 + LLM 판정이고 사람이 하나하나 본 건 아니에요.
- 비교 문항이 34 · 44개라 헛경보율 차이가 작으면 우연일 수 있어요. 두 LLM에서 같은 방향이 나오는지 같이 봐요.
- Gemini 무료 등급은 하루 500번이라, 두 모드 120문항(약 330번)을 돌리면 그날 거의 다 써요.

## 파일

| 파일 | 하는 일 |
| --- | --- |
| `config.py` | 시험지 · 빌려 쓰는 색인 · 에이전트 · 모드 · LLM 설정 |
| `retrieval.py` | v-table-01 v6 금융 조각 읽기, KURE 검색 · 쪽 읽기 |
| `agent.py` | 계산기 · 조각 번호 매기기 · 근거 번호 정리 · 거절 문장 (키 · 라이브러리 없이 테스트) |
| `bot.py` | LangGraph ReAct: agent ⇄ tools → finish |
| `app.py` | `POST /chat` (FastAPI) |
| `ui.py` | Streamlit 확인 화면 (도구 호출 · 본 조각 · 글자 그대로 비율, verbatim과 나란히) |
| `check.py` | 60문항 봇 답 받기, 문항 종류별 답 모양 · 글자 그대로 비율 · 답의 종류 |
| `judge.py` | 숫자 정답 없는 문항을 LLM으로 맞음 · 틀림 판정 |
| `compare.py` | 두 모드 결과 비교표 · 둘 다 맞은 문항 목록 |
| `make_questions.py` | 이 봇용 계산 · 결합 문항 후보 만들기 |
