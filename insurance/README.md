# insurance: 실손 약관 조항 단위 색인

12/29 실손 가이드 봇 제안용 색인이에요. 봇이 아니라 **조각을 만들어 `chatbot.chunk`에 넣는 스크립트**만 있어요. 봇은 이 조각을 `id like 'ins%'`로 골라 써요 (`common/genre.py`의 `insurance`).

## 문서 (HF `marker-agent/marker-rag-dec2026-insurance`, 비공개)

| doc_id | 회사 | 세대 | 판 (edition) |
| --- | --- | --- | --- |
| INS-D01 · D19 | 삼성화재 | 5 · 4 | 2605.1 · 2404 계약전환용 |
| INS-D12 · D13 · D14 | 현대해상 | 4 · 4 · 5 | Hi2307 · 다이렉트 2026.01.01 · 다이렉트 2026.05.06 |
| INS-D17 · D18 | DB손해보험 | 4 · 5 | 다이렉트 2604 · 다이렉트 2605 |
| INS-D22 · D23 · D24 | 표준 (금감원 표준약관) | 4 · 5 · 5 | 2021.7.1 · 2026.5.6 · 2027.1.1 시행본 |

D02 · D03(유병력자 · 노후 실손)은 일반 실손과 규칙이 달라 이번에 뺐어요. 2 · 3세대는 다음에 넣어요.

## 자르는 규칙

- 조항 단위로 자르고, 1,000자가 넘으면 ①② 항에서 나눠요. 쪽을 넘는 조항은 쪽마다 나누고 같은 조항 번호를 붙여요.
- 조항 중간에서 나뉜 조각은 첫 줄에 `[특약 이름 · 제N조 제목]`을 붙여요.
- 표는 행 중간에서 끊지 않고 조각마다 머리 행을 붙여요 (`v-table-01/textprep.py`). 목차 쪽과 목차가 표로 잡힌 것은 빼요.
- DB손해보험 PDF는 모든 쪽이 90도 돌아가 있고, 삼성화재는 두 단이라 화면 기준으로 왼쪽 단 → 오른쪽 단 순서로 읽어요.
- id · source · page는 팀 조각 형식 그대로예요 (`ins01-p23-c1`, source는 PDF 파일 이름).

## meta (jsonb)

| 키 | 값 |
| --- | --- |
| insurance_type | "실손" |
| company | 삼성화재 · 현대해상 · DB손해보험 · 표준 |
| generation | 4 · 5 |
| sale_start · sale_end | 확실한 것만 (모르면 null) |
| edition | 판 번호 (위 표) |
| policy_type | 보통약관 · 특약 이름 · 요약서 · 별표 · 관련 법규 · 용어 해설 등 |
| clause_no · clause_title | 제3조 / 3. (DB) 와 제목. 조항이 아닌 부분은 null |
| refs | 같은 문서 안에서 이 조각이 가리키는 조항 (제N조, N., 별표 N) |

## 실행 (맨 위 폴더에서)

```bash
pip install -r requirements.txt -r insurance/requirements-index.txt
python insurance/chunk_silson.py                       # data/chunks/ins-silson.jsonl (처음 6~7분, 다음부터 캐시)
python insurance/index_silson.py                       # KURE-v1 임베딩만 (캐시, CPU 약 2시간)
python insurance/index_silson.py --insert --bot <봇>   # + chatbot.chunk에 넣기 (이 봇 · ins% 행만 바꿈)
```

문서는 HF에서 `data/hf/marker-rag-dec2026-insurance/`에 받아 두거나 `--doc-dir`로 알려 주세요.

## 결과 (12/29)

4,563조각 (표 511). 조항 번호가 붙은 조각은 표준약관 95~97%, 삼성 · 현대 70~73%, DB 62~69%예요. 나머지는 요약서 · 별표 · 관련 법규 · 용어 해설처럼 조항이 아닌 부분이에요.
