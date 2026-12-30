"""실손 약관 → 조항 단위 조각 (jsonl). DB 넣기는 index_silson.py.

자르는 규칙 (건웅님 요청 12/29):
- 조항 단위로 자르고, 긴 조항은 ①② 항에서 나눈다.
- 쪽을 넘는 조항은 쪽마다 나누고 같은 조항 번호를 붙인다.
- 표는 중간에 끊지 않고 (행 단위), 조각마다 머리 행을 붙인다.
- id는 <문서 소문자, -d 빼고>-p<쪽>-c<순서>, page는 PDF 첫 장이 1, source는 PDF 파일 이름 (바꾸지 않음).
- meta: insurance_type("실손") · company · generation · sale_start · sale_end · effective_date · edition · policy_type · clause_no · clause_title · refs
  값이 없는 키는 넣지 않는다 (null 대신 키를 뺌). refs는 늘 목록.

사용 (marker-bots 맨 위에서, 문서는 HF marker-agent/marker-rag-dec2026-insurance를 data/hf/에 받아 둠):
    python insurance/chunk_silson.py [--doc-dir 경로]   (문서 일부만: 뒤에 INS-D01 …)
출력: data/chunks/ins-silson.jsonl (+ 문서별 요약 출력). 쪽 읽기 캐시는 data/chunks/cache/insurance/
(find_tables가 느려서 처음에는 10개 문서에 6~7분, 다음부터는 캐시로 몇 초)
"""

from __future__ import annotations

import csv
import glob
import hashlib
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # marker-bots
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v-table-01"))
from textprep import clean_table, norm, repeated_lines, split_table  # noqa: E402

ID_PREFIX = "ins"  # 조각 id 앞부분 (팀 형식: INS-D01 → ins01-p<쪽>-c<순서>). 봇은 id like 'ins%'로 거름
DOC_DIR = ROOT / "data" / "hf" / "marker-rag-dec2026-insurance"  # --doc-dir로 바꿀 수 있음
OUT = ROOT / "data" / "chunks" / "ins-silson.jsonl"
CACHE = ROOT / "data" / "chunks" / "cache" / "insurance"
CACHE_VER = "v3"  # _read_items를 바꾸면 올림 → 예전 캐시를 안 씀 (캐시는 좌표째 저장, 읽는 순서는 불러온 뒤 정함)

MAX = 1000  # 조각 글자 수 상한 (넘으면 ①② 항에서 나눔)
MIN = 30  # 이보다 짧은 조각은 같은 조항 다음 조각에 붙임

# 문서 표: (doc_id, 파일 glob, company, generation, edition, sale_start, sale_end, effective_date)
# sale_start는 날짜가 확실한 것만 (현대해상 상품 이름의 날짜). effective_date는 표준약관 시행일. 모르면 None (키를 뺌).
DOCS = [
    ("INS-D01", "pdfs/INS-D01 *", "삼성화재", 5, "2605.1", None, None, None),
    ("INS-D19", "pdfs/INS-D19 *", "삼성화재", 4, "2404 계약전환용", None, None, None),
    ("INS-D12", "pdfs/INS-D12 *", "현대해상", 4, "Hi2307", None, None, None),
    ("INS-D13", "pdfs/INS-D13 *", "현대해상", 4, "다이렉트 2026.01.01", "2026-01-01", None, None),
    ("INS-D14", "pdfs/INS-D14 *", "현대해상", 5, "다이렉트 2026.05.06", "2026-05-06", None, None),
    ("INS-D17", "pdfs/INS-D17 *", "DB손해보험", 4, "다이렉트 2604", None, None, None),
    ("INS-D18", "pdfs/INS-D18 *", "DB손해보험", 5, "다이렉트 2605", None, None, None),
    ("INS-D22", "std/STD-05-G4 *.pdf", "표준", 4, "2021.7.1 시행본", None, None, "2021-07-01"),
    ("INS-D23", "std/STD-05-G5 *.pdf", "표준", 5, "2026.5.6 시행본", None, None, "2026-05-06"),
    ("INS-D24", "std/STD-05 실손*.pdf", "표준", 5, "2027.1.1 시행본", None, None, "2027-01-01"),
]

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

# 조항 머리: "제4조 (보상하지 않는 사항)" · "제4조의2(…)" (삼성 · 현대 · 표준), "5-1. (보험가입금액 한도 등)" (DB)
# 제목 안에 괄호가 한 겹 더 있어도 됨: "제29조 (보험료의 납입을 연체하여 해지된 계약의 부활(효력회복))"
TITLE = r"((?:[^()（）【】\[\]]|[\(（][^()（）]*[\)）])+?)"
ART_A = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（【\[]\s*" + TITLE + r"\s*[\)）】\]]\s*$")  # 표준약관 제27조[…]
# 제목 뒤에 본문이 바로 붙은 줄 (표준약관: "제1조(보장종목) ① 회사가 …", "제2조(용어의 정의) 이 약관에서 …").
# 본문 속 인용은 뺌: 띄어쓰기 없이 조사가 붙음("…)에 따라"), 뒤에 "제4항"·"및"·"또는"이 옴. 번호가 앞 조항보다 커야 함 (chunk_doc)
ART_A_INLINE = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（\[]\s*" + TITLE.replace("+?", "{2,60}?") + r"\s*[\)）\]]"
                          r"(?=\s*[①-⑳]|\s*<개정|\s*<신설|\s+[가-힣「“])(?!\s+(제\s*\d|및|또는|등|에|의)(?![가-힣]))(?!\s*제\s*\d)")
ART_A_OPEN = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（【\[](?:[^)）】\]]|[\(（][^()（）]*[\)）])*$")
ART_B = re.compile(r"^(\d+(?:-\d+)?)\.\s*[\(（]\s*" + TITLE.replace("+?", "{2,60}?") + r"\s*[\)）]\s*$")  # DB: "32. (…부활(효력회복))"
# DB 제목에 괄호가 빠진 것 ("47. 설명서 교부 및 보험안내자료 등의 효력"). 앞 조항 바로 다음 번호일 때만 조항으로 봄
ART_B_BARE = re.compile(r"^(\d+)\.\s+([가-힣][^()（）.]{2,40})$")
# 본문 인용이 줄에서 나뉘어 줄 머리에 온 것: 앞줄이 조사 · 쉼표로 끝남 ("…본인부담의료비)는" / "제3조(보장종목별 보상내용)")
CONT_END = re.compile(r"([는은을를의및에와과로,]|또는|에서|따라)$")
# 현대해상 법규 머리 "법규42  전기통신사업법", 삼성 "[법규1] 의료법"
LAW_HEAD = re.compile(r"^\[?\s*법규\s*\d+\s*\]?\s+(\S.{1,40})$")
# 약관 칸 머리
PART = [
    (re.compile(r"약관\s*이용\s*(가이드북|Guide\s*Book)", re.I), "가이드북"),
    (re.compile(r"^(쉽게 이해하는 )?(상품 및 )?약관\s*요약서$|^시각화된\s*약관\s*요약서$"), "요약서"),
    (re.compile(r"^자주\s*발생하는\s*민원\s*예시$"), "민원 예시"),
    (re.compile(r"^보험용어\s*해설$"), "용어 해설"),
    (re.compile(r"^상품\s*안내$"), "상품 안내"),
    (re.compile(r"^별\s*표$"), "별표"),  # 뒤쪽 별표 구분 쪽
    (re.compile(r"^약관에서\s*인용된\s*법|^\[\s*법규\s*\d+\s*\]|^관련\s*법규$"), "관련 법규"),
    (re.compile(r"^요약서$"), "요약서"),
    (re.compile(r"^민원\s*예시$"), "민원 예시"),
    (re.compile(r"^용어사전$"), "용어 해설"),
    (re.compile(r"^가이드(북)?$"), "가이드북"),
    (re.compile(r"^(Ⅳ\.\s*)?[^\[\]:：]{0,40}보통약관$"), "보통약관"),
    (re.compile(r"^□\s*기본형\s*실손의료보험"), "보통약관"),  # 표준약관
]
STD_SPECIAL = re.compile(r"^□\s*(실손의료보험\s*특별약관.*)$")
SPECIAL = re.compile(r"^(?:\d+\.\s*|[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.\s*)?([^①-⑳\s□][^.。]{2,58}특별약관\d?(?:\s*[\(（][^()（）]{2,30}[\)）])?)$")  # 끝이 "특별약관1(중증 비급여 실손의료비)"인 제목도
HD_SECTION = re.compile(r"^([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)\.\s*(\S.{2,50}보장)$")  # 현대: Ⅰ.상해급여실손의료비(갱신형)보장 ("Ⅰ."이 따로 한 줄이면 다음 줄과 합침)
HD_NUM = re.compile(r"^[ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+\.$")
# 현대 비급여 특약 안 보장 칸: "1. 상해비급여실손의료비(갱신형)보장" (특약 안에서만)
HD_RIDER_SECTION = re.compile(r"^\d\.\s*(\S.{2,50}보장)$")
LIST_ITEM = re.compile(r"^\d+\.\s")
APPENDIX = re.compile(r"^[<〈【\[]\s*(붙임|불임|별표)\s*(\d*)\s*[>〉】\]]?\s*([^<〈]{0,30})")
NOISE = re.compile(r"^(☞\s*목차로\s*돌아가기|어려운 용어는 .{0,20}참고.*|\d+\s*/\s*\d+|-\s*\d+\s*-|\[\s*목\s*차\s*\])$")
# 숫자만 있는 줄은 쪽 번호일 때만 뺌 (page_offsets). 표 안 지급률 "55" 같은 줄은 남김
BARE_NUM = re.compile(r"^\d{1,4}$")
# 옆 칸 세로 글자 (보/통/약/관, 별/표): 짧은 한글 줄이 이어져 이 이름이 될 때만 뺌. 혼자 있는 "경우" · "만원"은 본문
SIDE_TAB = re.compile(r"^(보통약관|특별약관|약관|상품안내|별표|공통사항|보통약관공통사항|특약)$")
DOTS = re.compile(r"[·…‥\.]{6,}")
# 다른 법령 · 다른 약관을 가리키는 조문 (refs에서 뺌)
EXTERNAL = re.compile(r"(법|령|규칙|규정|약관|고시|」|｣|\))\s*$")


def clean_chars(s: str) -> str:
    out = []
    for ch in s:
        o = ord(ch)
        if 0xF02B1 <= o < 0xF02B1 + 20:  # DB 약관의 동그라미 숫자
            out.append(CIRCLED[o - 0xF02B1])
        elif 0xE000 <= o <= 0xF8FF or o >= 0xF0000:
            continue
        else:
            out.append(ch)
    return "".join(out).replace("\x01", " ")


def read_items(pdf: str) -> list[list[tuple]]:
    """쪽마다 읽는 순서대로 (순서, kind, 글) 목록. kind는 text / table. 표 찾기가 느려서 좌표째 캐시."""
    digest = hashlib.sha256(Path(pdf).read_bytes()).hexdigest()[:12]  # PDF를 새로 받으면 캐시도 새로
    cache = CACHE / f"{Path(pdf).stem}.{digest}.{CACHE_VER}.json"
    if cache.exists():
        raw = json.loads(cache.read_text(encoding="utf-8"))
    else:
        raw = _read_items(pdf)
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(raw, ensure_ascii=False), encoding="utf-8")
    pages = []
    for pg in raw:
        items = [(Box(*it[:4]), it[4], it[5]) for it in pg["items"]]
        pages.append([(i, k, t) for i, (_, k, t) in enumerate(reading_order(items, Box(*pg["rect"])))])
    return pages


class Box:  # pymupdf.Rect 대신 (캐시에서 불러올 때 pymupdf 없이)
    def __init__(self, x0, y0, x1, y1):
        self.x0, self.y0, self.x1, self.y1 = x0, y0, x1, y1


def _read_items(pdf: str) -> list[dict]:
    import pymupdf

    pages = []
    with pymupdf.open(pdf) as doc:
        for page in doc:
            found = [t for t in page.find_tables().tables if t.row_count >= 2 and t.col_count >= 2]
            # find_tables의 bbox는 이미 화면 기준, get_text 블록은 돌리기 전 좌표 → 블록만 rotation_matrix로 바꿈
            # (DB 약관은 모든 쪽이 90도 돌아가 있음)
            boxes = [pymupdf.Rect(t.bbox) for t in found]
            mds = [clean_table(clean_chars(t.to_markdown())) for t in found]
            rot = page.rotation_matrix
            items = []  # (화면 기준 Rect, kind, 글)
            for b in page.get_text("blocks"):
                if b[6] != 0:
                    continue
                r = pymupdf.Rect(b[:4]) * rot
                if not any((r & box).get_area() > 0.5 * r.get_area() for box in boxes):
                    items.append((r, "text", clean_chars(b[4])))
            for md, box in zip(mds, boxes):
                if md and len(DOTS.findall(md)) < 3:  # 목차가 표로 잡힌 것은 뺌
                    items.append((box, "table", md))
            pages.append({"rect": list(page.rect),  # page.rect는 이미 화면 기준
                          "items": [[*map(float, r), k, t] for r, k, t in items]})
    return pages


def reading_order(items: list[tuple], prect) -> list[tuple]:
    """두 단 쪽(삼성화재)은 왼쪽 단을 위→아래로 다 읽은 뒤 오른쪽 단. 한 단이면 위→아래.

    두 단: 가운데 오른쪽에서 시작하는 덩어리가 3개 이상이거나, 오른쪽에 쪽 높이 20% 넘는 표가 있고,
    가운데를 넘는 덩어리가 거의 없을 때. (12/30: 오른쪽 단이 큰 표 하나인 쪽(삼성 5세대 24쪽)을 한 단으로 읽던 것 고침)
    """
    mid = (prect.x0 + prect.x1) / 2
    right = [it for it in items if it[0].x0 >= mid - 5]
    left = [it for it in items if it[0].x0 < mid - 5]
    big_table = any(k == "table" and it.y1 - it.y0 >= 0.2 * (prect.y1 - prect.y0) for it, k, _ in right)
    cross = sum(1 for it in left if it[0].x1 > mid + 15 and it[0].y1 - it[0].y0 > 15)  # 쪽 번호처럼 낮은 줄은 셈에서 뺌
    two_col = (len(right) >= 3 or big_table) and cross <= max(1, len(left) // 5)
    key = lambda it: (round(it[0].y0), it[0].x0)  # noqa: E731
    if not two_col:
        return sorted(items, key=key)
    # 단에 안 걸치는 맨 위 제목(쪽 전체 폭)은 먼저
    return sorted(left, key=key) + sorted(right, key=key)


def page_offsets(pages: list[list[tuple]]) -> set[int]:
    """숫자만 있는 줄 가운데 쪽 번호인 것: (PDF 쪽 - 숫자)가 문서 쪽의 30% 넘게 같은 값이면 그 차이는 쪽 번호."""
    c = Counter()
    for pno, items in enumerate(pages, start=1):
        seen = set()
        for _, k, t in items:
            if k == "text":
                for line in t.splitlines():
                    if BARE_NUM.match(line.strip()):
                        seen.add(pno - int(line.strip()))
        c.update(seen)
    return {off for off, n in c.items() if n >= 0.3 * len(pages)}


def drop_side_tabs(stream: list[tuple]) -> list[tuple]:
    """짧은 한글 줄(2글자 이하)이 이어진 곳에서, 붙이면 SIDE_TAB 이름이 되는 부분(2줄 이상)만 뺌."""
    short = [k == "text" and len(s) <= 2 and re.fullmatch(r"[가-힣]+", s) is not None for k, s in stream]
    drop = set()
    i = 0
    while i < len(stream):
        if not short[i]:
            i += 1
            continue
        j = i
        while j < len(stream) and short[j]:
            j += 1
        a = i
        while a < j - 1:  # 이어진 짧은 줄 안에서 가장 긴 이름부터
            b = next((b for b in range(j, a + 1, -1) if SIDE_TAB.match("".join(s for _, s in stream[a:b]))), None)
            if b:
                drop.update(range(a, b))
                a = b
            else:
                a += 1
        i = j
    return [x for n, x in enumerate(stream) if n not in drop]


def clause_key(no: str | None) -> tuple:
    """"제19조의2" → (19, 2), DB "5-1." → (5, 1)."""
    m = re.match(r"제(\d+)조(?:의(\d+))?|(\d+)(?:-(\d+))?\.", no or "")
    if not m:
        return (0, 0)
    return (int(m.group(1)), int(m.group(2) or 0)) if m.group(1) else (int(m.group(3)), int(m.group(4) or 0))


def file_names() -> dict[str, str]:
    """documents.csv: doc_id → file_name."""
    with open(DOC_DIR / "documents.csv", encoding="utf-8", newline="") as f:
        return {r["doc_id"]: r["file_name"] for r in csv.DictReader(f)}


def meta_of(**kv) -> dict:
    """값이 없는(None) 키는 뺀다 (건웅님 12/30). refs는 빈 목록이어도 둠."""
    return {k: v for k, v in kv.items() if v is not None}


def is_toc(lines: list[str]) -> bool:
    dots = sum(1 for s in lines if DOTS.search(s))
    nums = sum(1 for s in lines if re.fullmatch(r"\d{1,3}", s))
    heads = sum(1 for s in lines if ART_A.match(s) or ART_B.match(s) or re.match(r"^제\s*\d+\s*조", s))
    return dots >= 5 or (heads >= 5 and nums >= 0.3 * len(lines)) or any(re.fullmatch(r"\[?\s*목\s*차\s*\]?", s) for s in lines[:6])


def find_refs(text: str, own: str | None, kind: str) -> list[str]:
    refs = []
    if kind == "A":
        ext, last = False, 0
        for m in re.finditer(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?", text):
            gap = text[last:m.start()]
            # 「국민건강보험법」제5조, 제53조, 제54조: 앞 조문이 법 조문이고 사이가 쉼표 · 및 · 항 · 호뿐이면 이것도 법 조문
            chained = ext and re.fullmatch(r"[\s,·ㆍ및또는과와]*(?:(?:제\s*\d+\s*(?:항|호|목)|의\s*\d+)[\s,·ㆍ및또는과와]*)*", gap)
            ext = bool(chained or EXTERNAL.search(text[max(0, m.start() - 12):m.start()]))
            last = m.end()
            if ext:
                continue
            refs.append(f"제{m.group(1)}조" + (f"의{m.group(2)}" if m.group(2) else ""))
    else:
        for m in re.finditer(r"(?<![\d.\-])(\d+(?:-\d+)?)\.\s*\(", text):
            refs.append(f"{m.group(1)}.")
    for m in re.finditer(r"별표\s*(\d+)", text):
        refs.append(f"별표 {m.group(1)}")
    seen, out = set(), []
    for r in refs:
        if r != own and r not in seen:
            seen.add(r)
            out.append(r)
    return out


def split_long(text: str) -> list[str]:
    """MAX를 넘으면 ①②·(1)(2) 줄에서 나누고, 그래도 길면 줄 단위로 채운다."""
    if len(text) <= MAX:
        return [text]
    parts, cur = [], []
    for line in text.splitlines():
        starts = re.match(rf"^\s*([{CIRCLED}]|\(\d+\)|\d+\))", line)
        if cur and starts and len("\n".join(cur)) >= MAX // 3:
            parts.append("\n".join(cur))
            cur = []
        cur.append(line)
    if cur:
        parts.append("\n".join(cur))
    out = []
    for p in parts:  # 항 하나가 그래도 길면 줄 단위로 채움
        if len(p) <= MAX:
            out.append(p)
            continue
        buf = ""
        for line in p.splitlines():
            if buf and len(buf) + len(line) + 1 > MAX:
                out.append(buf)
                buf = ""
            buf = f"{buf}\n{line}" if buf else line
        if buf:
            out.append(buf)
    # 너무 짧은 꼬리는 앞에 붙임
    merged = []
    for p in out:
        if merged and len(p) < MIN:
            merged[-1] += "\n" + p
        else:
            merged.append(p)
    return merged


def chunk_doc(doc_id, pattern, company, gen, edition, sale_start, sale_end, effective_date) -> list[dict]:
    pdf = glob.glob(str(DOC_DIR / pattern))[0]
    source = file_names()[doc_id]  # documents.csv의 file_name 그대로 (표준약관은 "std/…")
    assert Path(source).name == Path(pdf).name, (source, pdf)
    pages = read_items(pdf)
    drop = repeated_lines(["\n".join(t for _, k, t in items if k == "text") for items in pages], ratio=0.3)
    offsets = page_offsets(pages)
    kind = "B" if company == "DB손해보험" else "A"
    state = {"policy": "앞부분", "section": None, "no": None, "title": None, "prev": None, "prev_no": None}
    chunks = []
    for pno, items in enumerate(pages, start=1):
        # 줄로 풀기 (표는 한 덩어리)
        stream = []
        for _, k, t in items:
            if k == "table":
                stream.append(("table", t))
                continue
            for line in t.splitlines():
                s = line.strip()
                if not s or norm(s) in drop or NOISE.match(s):
                    continue
                if BARE_NUM.match(s) and pno - int(s) in offsets:  # 쪽 번호
                    continue
                stream.append(("text", s))
        stream = drop_side_tabs(stream)
        text_lines = [s for k, s in stream if k == "text"]
        if is_toc(text_lines):
            continue
        segs = []  # (state 복사, kind, [줄])

        def push(k, s):
            key = (state["policy"], state["section"], state["no"])
            if segs and segs[-1][0]["key"] == key and segs[-1][1] == k == "text":
                segs[-1][2].append(s)
            else:
                segs.append(({"key": key, **state}, k, [s]))

        def accept(key: tuple) -> bool:
            """새 조항 번호는 앞 조항보다 커야 함 (본문 인용 막기). 1조는 새 약관 시작이라 늘 받음. 별표 안이면 별표 앞 조항과 비교."""
            cur = state.get("prev_no") if state["policy"] == "별표" else state["no"]
            return cur is None or key > clause_key(cur) or key == (1, 0)

        last_text, last_head = "", False  # last_head: 앞줄이 "제1관 …" 같은 칸 제목 (조사로 끝나도 인용 아님)
        i = 0
        while i < len(stream):
            k, s = stream[i]
            if k == "table":
                push("table", s)
                last_text, last_head = "", False
                i += 1
                continue
            if HD_NUM.match(s) and i + 1 < len(stream) and stream[i + 1][0] == "text":  # 현대 "Ⅰ." / "상해급여…보장"
                joined = s + " " + stream[i + 1][1]
                if HD_SECTION.match(joined):
                    s = joined
                    i += 1
            # 조항 제목이 두 줄로 나뉜 경우 합침
            if ART_A_OPEN.match(s) and i + 1 < len(stream) and stream[i + 1][0] == "text":
                joined = s + " " + stream[i + 1][1]
                if ART_A.match(joined):
                    s = joined
                    i += 1
            part = next((name for rx, name in PART if rx.search(s) and len(s) < 45), None)
            m_sp = None
            if len(s) <= 60 and "이 특별약관" not in s and "[" not in s and "]" not in s and s.count("(") == s.count(")"):
                m_sp = SPECIAL.match(s)
            m_std = STD_SPECIAL.match(s)
            # 별표 · 붙임 제목 (한 줄 전체가 제목). 별표 안에서 조항 제목을 만나면 원래 칸으로 돌아감
            m_app = APPENDIX.match(s) if len(s) < 70 or re.match(r"^[<\[]\s*붙임\s*\d", s) else None
            m_sec = HD_SECTION.match(s)
            m_rsec = HD_RIDER_SECTION.match(s) if kind == "A" and "특별약관" in state["policy"] else None
            m_a = None
            if kind == "A" and (last_head or not CONT_END.search(last_text)):  # 앞줄이 조사로 끝나면 줄에서 나뉜 본문 인용
                m_a = ART_A.match(s) or ART_A_INLINE.match(s)
                if m_a and not accept((int(m_a.group(1)), int(m_a.group(2) or 0))):
                    m_a = None  # 본문 속 인용("제18조(…) 제4항", 특약2 제4조 안의 "제3조(…)")은 번호가 앞 조항보다 작음
            m_b = None
            if kind == "B":
                m_b = ART_B.match(s)
                if m_b and not accept(clause_key(f"{m_b.group(1)}.")):
                    m_b = None
                nxt = stream[i + 1][1] if i + 1 < len(stream) and stream[i + 1][0] == "text" else ""
                # 본문 번호 목록("1. 생명보험 / 2. 상해보험 / 3. 화재·도난…")은 괄호 없는 제목으로 보지 않음
                if not m_b and state["policy"] != "별표" and state["no"] and not LIST_ITEM.match(last_text) and not LIST_ITEM.match(nxt):
                    m_bare = ART_B_BARE.match(s)
                    if m_bare and clause_key(f"{m_bare.group(1)}.") == (clause_key(state["no"])[0] + 1, 0):
                        m_b = m_bare
            m_law = LAW_HEAD.match(s)
            if m_law:
                law = re.sub(r"\s+", " ", m_law.group(1)).strip()
                state.update(policy="관련 법규", section=law, no=None, title=None, prev=None, prev_no=None)
            elif part:
                if part != state["policy"]:  # 쪽마다 위에 찍힌 같은 칸 이름은 무시
                    state.update(policy=part, section=None, no=None, title=None, prev=None)
            elif m_sp or m_std:
                name = re.sub(r"\s+", " ", (m_sp or m_std).group(1)).strip()
                if name != state["policy"]:
                    state.update(policy=name, section=None, no=None, title=None)
            elif m_sec and state["policy"].startswith("보통약관"):
                state.update(section=m_sec.group(2).strip(), no=None, title=None)
            elif m_rsec:
                state.update(section=m_rsec.group(1).strip(), no=None, title=None)  # 현대 비급여 특약: 상해 · 질병 · 3대비급여
            elif state["section"] and state["policy"] == "보통약관" and re.match(r"^제\s*1\s*관", s):
                state.update(section=None, no=None, title=None)  # 현대: 상해 · 질병 보장 뒤 공통 부분 (제1관부터)
            elif m_app:
                title = re.sub(r"\s+", " ", f"{m_app.group(1)}{m_app.group(2)} {m_app.group(3)}").strip()
                title = re.sub(r"<개정.*$", "", title).strip().replace("불임", "붙임").replace("_", " ").rstrip(">〉 ")
                title = re.sub(r"\s+", " ", title)  # D19 원본 오타 "[불임2]", DB "<붙임2_…>"
                if state["policy"] != "별표":
                    state.update(prev=state["policy"], prev_no=state["no"])
                state.update(policy="별표", section=None, no=None, title=title)
            elif m_a:
                if state["policy"] == "별표" and state.get("prev"):  # 별표 안에서 조항이 나오면 원래 칸으로
                    state["policy"] = state["prev"]
                no = f"제{m_a.group(1)}조" + (f"의{m_a.group(2)}" if m_a.group(2) else "")
                state.update(no=no, title=m_a.group(3).strip())
            elif m_b:
                if state["policy"] == "별표" and state.get("prev"):
                    state["policy"] = state["prev"]
                state.update(no=f"{m_b.group(1)}.", title=m_b.group(2).strip())
            push("text", s)
            last_head = bool(re.match(r"^제\s*\d+\s*(관|장|절)", s)) or (last_head and len(s) < 30 and not m_a)
            last_text = s
            i += 1

        seq = 0
        carry = ""  # 너무 짧은 조각(제목만 있는 것 등)은 같은 조항 다음 조각에 붙임
        carry_key = None
        for st, k, body in segs:
            policy = st["policy"] + (f" · {st['section']}" if st["section"] else "")
            base_meta = meta_of(
                insurance_type="실손", company=company, generation=gen, sale_start=sale_start, sale_end=sale_end,
                effective_date=effective_date, edition=edition, policy_type=policy, clause_no=st["no"], clause_title=st["title"],
            )
            if k == "table":
                pieces, ctype = split_table(body[0], MAX), "표"
            else:
                text = "\n".join(body)
                if carry and carry_key == st["key"]:
                    text = carry + "\n" + text
                carry, carry_key = "", None
                if len(text) < MIN:
                    carry, carry_key = text, st["key"]
                    continue
                pieces, ctype = split_long(text), "문단"
            for piece in pieces:
                seq += 1
                head = f"[{policy}" + (f" · {st['no']} {st['title']}" if st["no"] else "") + "]"
                content = piece if piece.startswith((st["no"] or "\0")) else head + "\n" + piece
                chunks.append({
                    "id": f"{ID_PREFIX}{doc_id[5:]}-p{pno}-c{seq}",
                    "source": source, "page": pno, "chunk_type": ctype, "content": content,
                    "meta": {**base_meta, "refs": find_refs(piece, st["no"], kind)},
                })
        if carry and (ART_A.match(carry) or ART_B.match(carry) or ART_A_OPEN.match(carry)):
            carry = ""  # 쪽 끝에 조항 제목만 남은 것은 버림 (다음 쪽 조각 머리에 같은 조항 이름이 붙음)
        if carry:  # 쪽 끝에 남은 짧은 글 (다음 쪽은 쪽이 달라 못 붙임)
            seq += 1
            st = segs[-1][0]
            chunks.append({
                "id": f"{ID_PREFIX}{doc_id[5:]}-p{pno}-c{seq}", "source": source, "page": pno,
                "chunk_type": "문단", "content": carry,
                "meta": {**meta_of(insurance_type="실손", company=company, generation=gen, sale_start=sale_start, sale_end=sale_end,
                                   effective_date=effective_date, edition=edition,
                                   policy_type=st["policy"] + (f" · {st['section']}" if st["section"] else ""),
                                   clause_no=st["no"], clause_title=st["title"]),
                         "refs": find_refs(carry, st["no"], kind)},
            })
    return chunks


def main():
    global DOC_DIR
    import argparse

    ap = argparse.ArgumentParser(description="실손 약관 → 조항 단위 조각 jsonl")
    ap.add_argument("docs", nargs="*", help="이 문서만 (예: INS-D01). 없으면 전부")
    ap.add_argument("--doc-dir", type=Path, default=DOC_DIR, help="documents.csv · pdfs/ · std/가 있는 폴더")
    args = ap.parse_args()
    DOC_DIR = args.doc_dir
    want = set(args.docs)
    out = OUT
    out.parent.mkdir(parents=True, exist_ok=True)
    allc = []
    for d in DOCS:
        if want and d[0] not in want:
            continue
        cs = chunk_doc(*d)
        allc += cs
        pol = Counter(c["meta"]["policy_type"].split(" · ")[0] for c in cs)
        withno = sum(1 for c in cs if c["meta"].get("clause_no"))
        lens = sorted(len(c["content"]) for c in cs)
        print(f"{d[0]} {len(cs):5}조각 조항번호 {withno/len(cs):.0%} 표 {sum(c['chunk_type']=='표' for c in cs):4} "
              f"길이 중간 {lens[len(lens)//2]} 최대 {lens[-1]} | {dict(pol.most_common(6))}")
    ids = [c["id"] for c in allc]
    assert len(ids) == len(set(ids)), "id 겹침"
    with open(out, "w", encoding="utf-8") as f:
        for c in allc:
            f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(out, len(allc))


if __name__ == "__main__":
    main()
