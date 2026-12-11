# 표 · 이미지 쪽 글자 뽑기 비교 (OCR · VLM)

봇 · MARKER의 표 · 이미지 읽기에 쓸 도구를 고르려고 잰 실험이에요 (조영동 요청 12/10, 12/13까지).
LLM 답변은 부르지 않고, **PDF 한 쪽에서 글자를 얼마나 잘 뽑는지**만 봐요. 봇 · `common/`은 안 바꿔요.

## 실행

레포 맨 위에서:

```bash
pip install -r requirements.txt                    # 공용 (pypdf · google-genai 등)
pip install -r experiments/ocr/requirements.txt    # 이 실험만: pypdfium2 · rapidocr · onnxruntime
python experiments/ocr/compare_ocr.py --genres finance public commerce   # 네 방식 다
python experiments/ocr/compare_ocr.py --methods pypdf rapidocr            # 금융만, 두 방식만
```

- 필요한 것: `data/allganize/finance/`(금융), `data/hf/public/` · `data/hf/commerce/`(문서 PDF + 질문 파일). git에는 없어요.
- `gemini`만 `.env`의 `GOOGLE_API_KEY`가 필요해요.
- 결과: `data/ocr-compare/results/<시각>.json` (쪽 · 방식마다 찾은 조각 수 · 시간 · 토큰)
- 뽑은 글은 `data/ocr-compare/cache/`에 저장해서 다시 돌리면 건너뛰어요. 실패한 쪽은 저장하지 않아서 다시 돌리면 그 쪽만 다시 해요.

- 의존성은 이 폴더의 `requirements.txt`에만 있어요. 봇만 쓰는 사람에게는 안 깔려요.
- PyMuPDF는 AGPL이라 쓰지 않아요 (나중에 MIT로 공개할 MARKER로 옮기기 어려워서). 처음엔 PyMuPDF로 쟀고, pypdfium2로 바꾼 뒤 다시 재도 결과가 같았어요 (12/11).

## 방식

- 쪽: 공개 질문 중 `context_type`이 `table` · `image`인 질문의 정답 쪽 (봉인 질문은 안 씀)
  - 금융 15쪽 (표 5 · 이미지 10), 공공 14쪽 (표 11 · 이미지 3), 커머스 19쪽 (표 5 · 이미지 14)
  - 공공 p09(앙골라개황)는 받은 PDF가 47쪽(원본 48쪽)이라 정답 쪽이 1쪽 밀려서 뺐어요
- 후보
  - `pypdf`: 지금 `common/ingest.py`가 쓰는 방식 (PDF 안 글자층)
  - `pdfium`: 다른 글자층 추출기 (pypdfium2)
  - `rapidocr`: 로컬 OCR. 쪽을 pypdfium2로 200dpi 그림으로 바꿔 읽어요. **기본 모델은 중국어라 한글을 못 읽어서 PP-OCRv5 mobile 한국어 인식 모델**을 써요
  - `gemini`: VLM (`gemini-3.5-flash-lite`, temperature 0). 같은 그림 + "표는 마크다운, 그래프는 축 · 값을 글로" 지시
- 채점: 정답 문장 속 숫자와 3글자 이상 한글 단어가 뽑은 글에 들어 있나 (공백 · 쉼표 무시)
  - 표는 단위를 머리에 적어서 숫자 뒤 `%`는 떼고 찾아요. `2023`은 `'23`도 맞은 걸로 쳐요
  - 메인은 **정답 숫자** 기준이에요. 단어는 정답 문장이 쪽에 없는 말로 풀어 써서 낮게 나와요

## 결과 (12/11, 48쪽 · 정답 숫자 137개)

| 장르 | pypdf (지금) | RapidOCR 한국어 | Gemini flash-lite |
| --- | --- | --- | --- |
| 금융 표 / 이미지 | 100% / **4%** | 93% / 96% | 100% / 89% |
| 공공 표 / 이미지 | 87% / 100% | 92% / 100% | 92% / 100% |
| 커머스 표 / 이미지 | 79% / **61%** | 79% / 97% | 79% / 94% |
| **전체 표** | 88% | 89% | 91% |
| **전체 이미지** | **45%** | **97%** | 93% |
| **전체** | 66% | **93%** | 92% |
| 쪽당 시간 | 0.1초 | 약 5초 (CPU) | 약 4.5초 |

pypdfium2는 pypdf와 숫자가 같아요. Gemini 토큰은 48쪽에 입력 5.7만 · 출력 3.6만이에요.

- **표**는 글자층에 들어 있어서 지금 방식으로도 거의 다 읽어요.
- **이미지**는 장르마다 달라요. 금융 그래프는 그림이라 pypdf가 거의 못 읽고(4%), 공공 그래프는 숫자가 글자층에 있어서 100%예요. 커머스는 그 중간(61%)이에요.
- 세 방식이 모두 놓친 숫자는 대부분 **정답에서 계산한 값**(증감률 · 차이)이라 도구로는 못 풀어요.

**추천**: 글자가 있는 쪽은 지금처럼 pypdf, 이미지 쪽만 RapidOCR 한국어로 읽어요 (로컬 · 무료, 같은 쪽은 늘 같은 결과). Gemini는 2순위 후보예요.

**한계**: 48쪽이라 표본이 작아요. 숫자가 없는 그래프 문항은 이 기준으로 잴 수 없어요. 어떤 쪽에 OCR을 돌릴지(그림 유무 · 글자 수) 고르는 방법은 아직 안 쟀어요.
