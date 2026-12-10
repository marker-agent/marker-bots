# Frony 임베딩 · 리랭커 1차 선별

공개 데이터 [FronyAI/ko-multisource-retrieval-dataset](https://huggingface.co/datasets/FronyAI/ko-multisource-retrieval-dataset)로
임베딩 · 리랭커 후보를 먼저 걸러 보는 실험이에요. **최종 선택은 korag 행정 튜닝 82문항으로 다시 재요.** 여기 점수는 후보를 줄이는 데만 써요.

## 실행

레포 맨 위에서:

```bash
pip install -r requirements.txt
hf download FronyAI/ko-multisource-retrieval-dataset --repo-type dataset --local-dir data/frony
python experiments/frony/eval_retrieval.py                                   # 후보 전부 (CPU에서 몇 시간)
python experiments/frony/eval_retrieval.py --models ko-sroberta e5-small --rerankers none   # 빠르게
```

- 결과: `data/frony/results/<시각>-s<seed>-n<개수>.json` (전체 + 출처별 지표)
- 임베딩은 `data/frony/cache/`에 저장해서 다시 돌리면 건너뛰어요.
- `data/`는 git에 안 올라가요.

## 방식

- **`AI허브_금융법률`은 빼요.** 실험한 12/2에는 W6 시험이 법률이라 뺐어요. 12/9에 W6가 처음 보는 장르로 바뀌었지만, 아래 결과와 비교할 수 있게 그대로 빼 둬요.
- stage1 valid만 써요. stage2에는 출처(`dataset`) 열이 없어서 금융법률을 확실히 걸러낼 수 없어요.
- NLI · STS · 요약 · 이벤트처럼 "질문 → 문단 찾기"가 아닌 출처도 빼요. 남은 11개 출처에서 100개씩 뽑아요 (seed 20261202).
- 뽑힌 질문의 정답 문단을 모두 모아 검색 대상으로 써요 (1,099개).
- 지표: hit@1 · hit@5 · hit@10 · MRR@10
- 리랭커: 기준 임베딩(`ko-sroberta`) top 20을 다시 매겨요. CPU에서 느려서 출처마다 20개(220문항)만 써요.

## 결과 (12/2, CPU)

임베딩, 1,100문항:

| 모델 | hit@1 | hit@5 | MRR | 시간 |
| --- | --- | --- | --- | --- |
| ko-sroberta (팀 기준) | 0.681 | 0.826 | 0.743 | 약 5분 |
| multilingual-e5-small | 0.833 | 0.928 | 0.875 | 약 4분 |
| multilingual-e5-base | 0.840 | 0.945 | 0.885 | 약 16분 |
| bge-m3 | 0.874 | 0.962 | 0.912 | 약 42분 |
| **KURE-v1** | **0.902** | **0.982** | **0.937** | 약 37분 |

리랭커, ko-sroberta top 20 → 다시 매기기, 220문항:

| 리랭커 | hit@1 | hit@5 | MRR |
| --- | --- | --- | --- |
| 없음 (ko-sroberta) | 0.682 | 0.850 | 0.754 |
| bge-reranker-v2-m3 | 0.895 | 0.923 | 0.908 |
| **bge-reranker-v2-m3-ko** | **0.909** | **0.927** | **0.919** |

- 표(LGNLP) 질문에서 ko-sroberta가 특히 약해요 (hit@1 0.17). KURE-v1은 0.78이에요.
- 리랭커는 CPU에서 220문항에 2시간이 넘게 걸려요. 실제 봇에서는 후보 수를 줄여야 해요.
- 자세한 표는 노션 "평가 · 실험" → 문건후 실험 기록에 있어요.
