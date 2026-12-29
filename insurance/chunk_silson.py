"""실손 약관 → 조항 단위 조각 (jsonl). DB에는 안 넣는다 (meta 칸이 생긴 뒤 따로).

자르는 규칙 (건웅님 요청 12/29):
- 조항 단위로 자르고, 긴 조항은 ①② 항에서 나눈다.
- 쪽을 넘는 조항은 쪽마다 나누고 같은 조항 번호를 붙인다.
- 표는 중간에 끊지 않고 (행 단위), 조각마다 머리 행을 붙인다.
- id는 <문서 소문자, -d 빼고>-p<쪽>-c<순서>, page는 PDF 첫 장이 1, source는 PDF 파일 이름 (바꾸지 않음).
- meta: insurance_type("실손") · company · generation · sale_start · sale_end · edition · policy_type · clause_no · clause_title · refs

사용 (marker-bots 맨 위에서, 문서는 HF marker-agent/marker-rag-dec2026-insurance를 data/hf/에 받아 둠):
    python insurance/chunk_silson.py [INS-D01 ...] [--doc-dir 경로]
출력: data/chunks/ins-silson.jsonl (+ 문서별 요약 출력). 쪽 읽기 캐시는 data/chunks/cache/insurance/
(find_tables가 느려서 처음에는 10개 문서에 6~7분, 다음부터는 캐시로 몇 초)
"""

from __future__ import annotations

import glob
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent  # marker-bots
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "v-table-01"))
from common import genre  # noqa: E402
from textprep import clean_table, norm, repeated_lines, split_table  # noqa: E402

DOC_DIR = genre.paths("insurance").DOC_DIR  # --doc-dir로 바꿀 수 있음
OUT = ROOT / "data" / "chunks" / "ins-silson.jsonl"
CACHE = ROOT / "data" / "chunks" / "cache" / "insurance"

MAX = 1000  # 조각 글자 수 상한 (넘으면 ①② 항에서 나눔)
MIN = 30  # 이보다 짧은 조각은 같은 조항 다음 조각에 붙임

# 문서 표: (doc_id, 파일 glob, company, generation, edition, sale_start, sale_end)
# sale_start는 날짜가 확실한 것만 (현대해상 파일 이름 날짜 · 표준약관 시행일). 모르면 None.
DOCS = [
    ("INS-D01", "pdfs/INS-D01 *", "삼성화재", 5, "2605.1", None, None),
    ("INS-D19", "pdfs/INS-D19 *", "삼성화재", 4, "2404 계약전환용", None, None),
    ("INS-D12", "pdfs/INS-D12 *", "현대해상", 4, "Hi2307", None, None),
    ("INS-D13", "pdfs/INS-D13 *", "현대해상", 4, "다이렉트 2026.01.01", "2026-01-01", None),
    ("INS-D14", "pdfs/INS-D14 *", "현대해상", 5, "다이렉트 2026.05.06", "2026-05-06", None),
    ("INS-D17", "pdfs/INS-D17 *", "DB손해보험", 4, "다이렉트 2604", None, None),
    ("INS-D18", "pdfs/INS-D18 *", "DB손해보험", 5, "다이렉트 2605", None, None),
    ("INS-D22", "std/STD-05-G4 *.pdf", "표준", 4, "2021.7.1 시행본", "2021-07-01", None),
    ("INS-D23", "std/STD-05-G5 *.pdf", "표준", 5, "2026.5.6 시행본", "2026-05-06", None),
    ("INS-D24", "std/STD-05 실손*.pdf", "표준", 5, "2027.1.1 시행본", "2027-01-01", None),
]

CIRCLED = "①②③④⑤⑥⑦⑧⑨⑩⑪⑫⑬⑭⑮⑯⑰⑱⑲⑳"

# 조항 머리: "제4조 (보상하지 않는 사항)" · "제4조의2(…)" (삼성 · 현대 · 표준), "5-1. (보험가입금액 한도 등)" (DB)
ART_A = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（【]\s*([^)）】]+?)\s*[\)）】]\s*$")
# 제목 뒤에 본문이 바로 붙은 줄 (표준약관: "제1조(보장종목) ① 회사가 …"). 조사가 이어지면 본문 속 인용이라 뺌
ART_A_INLINE = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（]\s*([^)）]{2,40}?)\s*[\)）]\s*(?=[①-⑳]|<개정|<신설|\s+[가-힣「“])(?!\s*(에|의|를|및|와|과|부터|에서|까지|이|가|은|는|에도|로|으로|·|,))")
ART_A_OPEN = re.compile(r"^제\s*(\d+)\s*조(?:\s*의\s*(\d+))?\s*[\(（【][^)）】]*$")
ART_B = re.compile(r"^(\d+(?:-\d+)?)\.\s*[\(（]\s*([^)）]{2,40}?)\s*[\)）]\s*$")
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
HD_SECTION = re.compile(r"^([ⅠⅡⅢⅣⅤⅥⅦⅧⅨⅩ]+)\.\s*(\S.{2,50}보장)$")  # 현대: Ⅰ.상해급여실손의료비(갱신형)보장
APPENDIX = re.compile(r"^[<〈【\[]\s*(붙임|불임|별표)\s*(\d*)\s*[>〉】\]]?\s*([^<〈]{0,30})")
NOISE = re.compile(r"^(☞\s*목차로\s*돌아가기|어려운 용어는 .{0,20}참고.*|\d+\s*/\s*\d+|-?\s*\d+\s*-?|\[\s*목\s*차\s*\])$")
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
    """쪽마다 (y, kind, 글) 목록. kind는 text / table. 표 안 글 덩어리는 표 쪽에서 읽음. 표 찾기가 느려서 캐시."""
    cache = CACHE / (Path(pdf).stem + ".json")
    if cache.exists():
        return [[tuple(x) for x in page] for page in json.loads(cache.read_text(encoding="utf-8"))]
    pages = _read_items(pdf)
    cache.parent.mkdir(parents=True, exist_ok=True)
    cache.write_text(json.dumps(pages, ensure_ascii=False), encoding="utf-8")
    return pages


def _read_items(pdf: str) -> list[list[tuple]]:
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
            pages.append([(i, k, t) for i, (_, k, t) in enumerate(reading_order(items, page.rect))])  # page.rect는 이미 화면 기준
    return pages


def reading_order(items: list[tuple], prect) -> list[tuple]:
    """두 단 쪽(삼성화재)은 왼쪽 단을 위→아래로 다 읽은 뒤 오른쪽 단. 한 단이면 위→아래."""
    mid = (prect.x0 + prect.x1) / 2
    right = [it for it in items if it[0].x0 >= mid - 5]
    left = [it for it in items if it[0].x0 < mid - 5]
    two_col = len(right) >= 3 and sum(1 for it in left if it[0].x1 > mid + 15) <= max(1, len(left) // 5)
    key = lambda it: (round(it[0].y0), it[0].x0)  # noqa: E731
    if not two_col:
        return sorted(items, key=key)
    # 단에 안 걸치는 맨 위 제목(쪽 전체 폭)은 먼저
    return sorted(left, key=key) + sorted(right, key=key)


def is_toc(lines: list[str]) -> bool:
    dots = sum(1 for s in lines if DOTS.search(s))
    nums = sum(1 for s in lines if re.fullmatch(r"\d{1,3}", s))
    heads = sum(1 for s in lines if ART_A.match(s) or ART_B.match(s) or re.match(r"^제\s*\d+\s*조", s))
    return dots >= 5 or (heads >= 5 and nums >= 0.3 * len(lines)) or any(re.fullmatch(r"\[?\s*목\s*차\s*\]?", s) for s in lines[:6])


def find_refs(text: str, own: str | None, kind: str) -> list[str]:
    refs = []
    if kind == "A":
        for m in re.finditer(r"제\s*(\d+)\s*조(?:\s*의\s*(\d+))?", text):
            if EXTERNAL.search(text[max(0, m.start() - 12):m.start()]):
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


def chunk_doc(doc_id, pattern, company, gen, edition, sale_start, sale_end) -> list[dict]:
    pdf = glob.glob(str(DOC_DIR / pattern))[0]
    source = Path(pdf).name
    pages = read_items(pdf)
    drop = repeated_lines(["\n".join(t for _, k, t in items if k == "text") for items in pages], ratio=0.3)
    kind = "B" if company == "DB손해보험" else "A"
    state = {"policy": "앞부분", "section": None, "no": None, "title": None, "prev": None}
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
                if len(s) <= 2 and re.fullmatch(r"[가-힣]+", s):  # 세로 칸 글자 (보/통/약/관)
                    continue
                stream.append(("text", s))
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

        i = 0
        while i < len(stream):
            k, s = stream[i]
            if k == "table":
                push("table", s)
                i += 1
                continue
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
            m_a = (ART_A.match(s) or ART_A_INLINE.match(s)) if kind == "A" else None
            m_b = ART_B.match(s) if kind == "B" else None
            if part:
                if part != state["policy"]:  # 쪽마다 위에 찍힌 같은 칸 이름은 무시
                    state.update(policy=part, section=None, no=None, title=None, prev=None)
            elif m_sp or m_std:
                name = re.sub(r"\s+", " ", (m_sp or m_std).group(1)).strip()
                if name != state["policy"]:
                    state.update(policy=name, section=None, no=None, title=None)
            elif m_sec and state["policy"].startswith("보통약관"):
                state.update(section=m_sec.group(2).strip(), no=None, title=None)
            elif m_app:
                title = re.sub(r"\s+", " ", f"{m_app.group(1)}{m_app.group(2)} {m_app.group(3)}").strip()
                title = re.sub(r"<개정.*$", "", title).strip().replace("불임", "붙임").replace("_", " ").rstrip(">〉 ")
                title = re.sub(r"\s+", " ", title)  # D19 원본 오타 "[불임2]", DB "<붙임2_…>"
                prev = state["policy"] if state["policy"] != "별표" else state.get("prev")
                state.update(policy="별표", section=None, no=None, title=title, prev=prev)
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
            i += 1

        seq = 0
        carry = ""  # 너무 짧은 조각(제목만 있는 것 등)은 같은 조항 다음 조각에 붙임
        carry_key = None
        for st, k, body in segs:
            policy = st["policy"] + (f" · {st['section']}" if st["section"] else "")
            base_meta = {
                "insurance_type": "실손", "company": company, "generation": gen, "sale_start": sale_start, "sale_end": sale_end,
                "edition": edition, "policy_type": policy, "clause_no": st["no"], "clause_title": st["title"],
            }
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
                    "id": f"{doc_id.lower().replace('-d', '')}-p{pno}-c{seq}",
                    "source": source, "page": pno, "chunk_type": ctype, "content": content,
                    "meta": {**base_meta, "refs": find_refs(piece, st["no"], kind)},
                })
        if carry and (ART_A.match(carry) or ART_B.match(carry) or ART_A_OPEN.match(carry)):
            carry = ""  # 쪽 끝에 조항 제목만 남은 것은 버림 (다음 쪽 조각 머리에 같은 조항 이름이 붙음)
        if carry:  # 쪽 끝에 남은 짧은 글 (다음 쪽은 쪽이 달라 못 붙임)
            seq += 1
            st = segs[-1][0]
            chunks.append({
                "id": f"{doc_id.lower().replace('-d', '')}-p{pno}-c{seq}", "source": source, "page": pno,
                "chunk_type": "문단", "content": carry,
                "meta": {"insurance_type": "실손", "company": company, "generation": gen, "sale_start": sale_start, "sale_end": sale_end,
                         "edition": edition, "policy_type": st["policy"] + (f" · {st['section']}" if st["section"] else ""),
                         "clause_no": st["no"], "clause_title": st["title"], "refs": find_refs(carry, st["no"], kind)},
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
        withno = sum(1 for c in cs if c["meta"]["clause_no"])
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
