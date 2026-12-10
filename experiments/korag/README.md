# korag 행정 82문항 임베딩 · 리랭커 최종 비교

[Frony 1차 선별](../frony/README.md)에서 남은 후보를 **실제 봇과 같은 조각**으로 다시 잰 실험이에요.
LLM은 부르지 않고 검색만 봐요.

## 실행

레포 맨 위에서:

```bash
python korag-admin/fetch_korag.py                 # data/korag/ (한 번만)
python experiments/korag/compare_models.py        # 전부 (CPU에서 몇 시간)
python experiments/korag/compare_models.py --models ko-sroberta e5-small --rerankers none   # 빠르게
```

- 결과: `data/korag-compare/results/<시각>-tune.json` (요약 + 문항별 정답 순위)
- 조각 · 임베딩 · 리랭커 점수는 `data/korag-compare/cache/`에 저장해서 다시 돌리면 건너뛰어요.
  캐시 이름에 조각 · 질문 내용의 해시가 들어가서, 데이터가 바뀌면 예전 캐시를 읽지 않아요.
- `--part test`(시험용 28문항)는 설정을 확정한 뒤에만 써요.

## 방식

- 문서 · 조각: `korag-admin/ingest.py`와 같아요. 행정 PDF 108개 → 1000자 · 겹침 100 → 5,510조각, page는 1부터
- 질문: `korag-admin/splits.json`의 튜닝용 82개만
- 정답: 1등~k등 조각 중 하나라도 (정답 파일, 정답 쪽)이면 hit (`korag-admin/evaluate.py`와 같은 기준)
- 단계
  - dense: 임베딩만, top 20
  - hybrid: 벡터 20 + BM25 20 → RRF → 20개 (v2와 같은 후보 만드는 법)
  - rerank: hybrid 후보 20개를 리랭커로 다시 매김 (v2와 같음)
- 임베딩 최대 길이 512토큰 (bge-m3 · KURE 기본 8192는 CPU에서 너무 느림)

## 결과 (12/4, CPU, 튜닝 82문항 · 1문항 = 1.2%p)

| 구성 | hit@1 | hit@5 | hit@20 |
| --- | --- | --- | --- |
| BM25만 | 0.366 | 0.817 | 0.927 |
| ko-sroberta (dense) | 0.463 | 0.634 | 0.829 |
| e5-small (dense) | 0.439 | 0.720 | 0.890 |
| bge-m3 (dense) | 0.598 | 0.890 | 0.951 |
| **KURE-v1 (dense)** | **0.610** | **0.915** | **0.963** |
| ko-sroberta + BM25 | 0.524 | 0.842 | 0.951 |
| e5-small + BM25 | 0.451 | 0.842 | 0.939 |
| bge-m3 + BM25 | 0.500 | 0.927 | 0.963 |
| KURE-v1 + BM25 | 0.561 | 0.915 | 0.963 |
| ko-sroberta + BM25 → ko-reranker (지금 v2) | 0.634 | 0.939 | 0.951 |
| ko-sroberta + BM25 → bge-reranker-v2-m3-ko | 0.658 | 0.927 | 0.951 |
| KURE-v1 + BM25 → ko-reranker | 0.622 | 0.951 | 0.963 |
| **KURE-v1 + BM25 → bge-reranker-v2-m3-ko** | **0.683** | **0.951** | **0.963** |

- 임베딩은 **KURE-v1**이 1위예요 (Frony 1차 선별과 같은 결과). bge-m3과는 hit@1 1문항 차이예요.
- 강한 임베딩에서는 BM25를 섞으면 hit@1이 떨어져요 (KURE-v1 0.610 → 0.561). **리랭커 없이 간다면 KURE-v1만 쓰는 게 나아요.**
- 리랭커를 붙이면 **bge-reranker-v2-m3-ko**가 1위예요 (같은 KURE 후보에서 ko-reranker보다 hit@1 +5문항).
- 시간: 리랭커는 CPU에서 문항당 약 33초 (후보 20개), 임베딩은 5,510조각에 KURE-v1 약 2시간 20분 · bge-m3 약 2시간 10분 · e5-small 약 12분.

### 추가: BM25 없이 리랭커 (12/5, 영동님 요청)

`--rerank-on dense`: 벡터 검색 20개를 바로 리랭커에 넘겨요.

| 구성 | hit@1 | hit@5 |
| --- | --- | --- |
| KURE-v1 → ko-reranker | 0.634 | 0.951 |
| **KURE-v1 → bge-reranker-v2-m3-ko** | **0.683** | **0.951** |
| KURE-v1 + BM25 → bge-reranker-v2-m3-ko | 0.683 | 0.951 |

- 행정 문서에서는 KURE-v1이 이미 후보 20개 안에 정답을 다 넣어서 (hit@20 0.963 같음), BM25를 빼도 리랭커 결과가 같아요.

## 금융 공통 30 (`compare_finance.py`, 12/5)

행정에서 본 "BM25가 필요 없다"가 숫자가 많은 금융 문서에서도 맞는지 확인했어요.

```bash
python experiments/korag/compare_finance.py     # data/allganize/finance (common/ingest.py와 같은 데이터)
```

- 조각: `common/ingest.py`와 같아요 (PDF 10개, 1000자 · 겹침 0 → 368조각). 질문: 공통 30 (시험 30은 파일에 없음)
- ko-sroberta hit@1 0.367이 `ingest.py --check` 기준값 37%와 같아서 조각이 팀 설정과 맞는 걸 확인했어요.

| 구성 | hit@1 | hit@5 | hit@20 | 글(15) | 표(5) |
| --- | --- | --- | --- | --- | --- |
| ko-sroberta (팀 기준) | 0.367 | 0.467 | 0.567 | 0.53 | 0.60 |
| ko-sroberta + BM25 | 0.433 | 0.533 | 0.700 | 0.53 | 1.00 |
| KURE-v1 | 0.467 | 0.633 | 0.733 | 0.73 | 0.60 |
| KURE-v1 + BM25 | 0.500 | 0.667 | 0.700 | 0.73 | 0.80 |
| BM25만 | 0.600 | 0.667 | 0.667 | 0.87 | 1.00 |
| **KURE-v1 → bge-reranker-v2-m3-ko** | **0.633** | 0.667 | 0.733 | **0.93** | **1.00** |
| KURE-v1 + BM25 → bge-reranker-v2-m3-ko | 0.633 | 0.700 | 0.700 | 0.93 | 1.00 |

(글 · 표 칸은 유형별 hit@1)

- **이미지 질문 10개는 모든 방식이 0이에요.** 정답 쪽에 글자가 없어서 검색으로는 못 찾아요 (v4 OCR · 캡션 몫). 그래서 hit@1 최대가 0.667이에요.
- 행정과 달리 금융에서는 **BM25가 강해요.** 숫자 · 고유명사가 그대로 맞아서 BM25만으로 글 13/15 · 표 5/5. 임베딩만으로는 표에서 약해요 (3/5).
- 그래도 리랭커를 붙이면 BM25 유무와 상관없이 같은 점수(0.633)예요. 리랭커 없이 간다면 금융은 KURE-v1 + BM25가 KURE-v1만보다 나아요.
- 30문항이라 1문항 = 3.3%p예요.
