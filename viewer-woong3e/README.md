# viewer-woong3e

woong3e 봇(v1 · v2 · v3)을 한 화면에서 확인하는 Streamlit 화면이에요 (이슈 #44, 개발 확인용).
질문 · 답 · 검색 근거 조각(문서 · 쪽 · 내용) · 점수 · 버전 선택을 보여 줘요.

```bash
pip install -r requirements.txt      # streamlit이 새로 들어감
streamlit run viewer-woong3e/viewer.py   # 레포 맨 위에서
```

- 먼저 레포 README "0. 준비"를 끝내요 (`.env`의 `GOOGLE_API_KEY`, 공통 Chroma). v3은 `python v3-woong3e/kure_store.py`로 만든 KURE Chroma도 있어야 해요.
- 왼쪽에서 버전을 고르고, 질문을 직접 쓰거나 금융 공통 30에서 골라요.
- 답과 LLM에 넘긴 조각은 각 버전 `bot.py`의 `ask()` 그대로예요. 봇 코드는 고치지 않았어요 (v1은 읽기 전용).
- 근거 표: 위 5개 후보와 코사인 유사도(모든 버전 같은 잣대로 다시 잼). v2 · v3은 벡터 순위 · BM25 점수/순위 · RRF 점수도 보여요. ✅는 LLM에 넘긴 조각.
- 버전마다 처음 한 번은 임베딩 모델을 올리느라 오래 걸려요 (v3 KURE-v1 약 2.3GB).
- Gemma로 보고 싶으면 `V2_LLM=gemma` / `V3_LLM=gemma`를 붙여 켜요.
