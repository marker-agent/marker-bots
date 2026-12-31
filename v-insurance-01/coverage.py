"""보장 규칙표: 4 · 5세대 실손의 자기부담 · 한도 · 면책을 근거 조항과 함께.

숫자는 표준약관에서 옮겼다. 4세대는 2021.7.1 시행본, 5세대는 2026.5.6 시행본 (2027.1.1 시행본은 시행 전이라 쓰지 않는다).
4세대 표준약관 쪽 번호는 12/30에 다시 올라온 PDF(29쪽) 기준이다. 그전 PDF에 빠진 글이 있어 넣었던 삼성화재 4세대 약관 근거도 그대로 둔다.
파이썬 기본 기능만 쓴다.
"""

from __future__ import annotations

import copy
import re

G4 = "std/STD-05-G4 실손의료보험 표준약관 4세대 (2021.7.1 시행본).pdf"
G5 = "std/STD-05-G5 실손의료보험 표준약관 5세대 (2026.5.6 시행본).pdf"
SAMSUNG4 = "INS-D19 삼성화재 다이렉트 실손의료비보험(2404 계약전환용) 약관 [4세대].pdf"

VISITS = ("입원", "통원", "약 처방")
MAN = 10_000
TITLES = {"제3조": "보장종목별 보상내용", "제4조": "보상하지 않는 사항", "제5조": "보험가입금액 한도 등",
          "제6조": "보험가입금액 한도 등"}  # 삼성화재 4세대 보통약관은 표준약관보다 번호가 하나씩 크다


def _refs(*items: tuple) -> list[dict]:
    """(문서, 조항, 쪽, 쪽 …) 여러 개를 refs로."""
    return [{"source": src, "page": p, "clause_no": no, "clause_title": TITLES[no]} for src, no, *pages in items for p in pages]


def _tiers(clinic: int, big: int | None = None) -> dict:
    """통원 1회 최소 공제. 종합병원은 상급종합병원과 같은 칸이다 ("병원"에는 종합병원이 들어가지 않는다)."""
    return {"의원": clinic, "병원": clinic, "상급종합병원": clinic if big is None else big}


def _rule(id: str, generation: int, pay: str, group: str, refs: list[dict], keywords: tuple = (), visit: str | None = None,
          covered: bool = True, self_pct: int | None = None, min_deduct: dict | None = None, limit_visit: int | None = None,
          limit_year: int | None = None, limit_count: int | None = None, self_cap_year: int | None = None, note: str = "",
          by_hospital: dict | None = None, limit_day: int | None = None) -> dict:
    """limit_day: 1일 평균 한도 (병실료). by_hospital: 병원 종류에 따라 달라지는 숫자만 (예: {"의원": {"limit_visit": 3000000}}). 없으면 None."""
    return {"id": id, "generation": generation, "pay": pay, "group": group, "keywords": list(keywords), "visit": visit,
            "covered": covered, "self_pct": self_pct, "min_deduct": min_deduct, "limit_visit": limit_visit, "limit_day": limit_day,
            "limit_year": limit_year, "limit_count": limit_count, "self_cap_year": self_cap_year, "by_hospital": by_hospital, "note": note, "refs": refs}


# ── 치료 이름 ──
PHYSIO = ("도수", "체외충격파", "증식치료", "프롤로")
PHYSIO5 = (*PHYSIO, "이학요법", "신장분사", "FIMS", "기능적근육내자극")
INJECT = ("주사",)
MRI = ("MRI", "MRA", "자기공명영상", "엠알아이")
SURE_ROOM = ("상급병실", "1인실", "특실")
ROOM = (*SURE_ROOM, "2인실", "3인실", "병실료", "병실비", "입원실료", "병실차액")  # 뒤의 것은 급여 병실일 수도 있다
BIRTH = ("임신", "출산", "분만", "자연분만", "유도분만", "제왕절개", "산후")
FERTILITY = ("난임", "불임", "시험관", "인공수정", "보조생식", "습관성유산")
# 주사 · 체외충격파라는 말이 들어 있어도 전용 규칙이 아닌 것 (일반 규칙으로 본다)
NOT_SPECIAL = ("항암", "항생", "항진균", "희귀의약품", "쇄석")

# 짧아서 다른 말에 섞여 나오는 것 ("무릎의 치료" · "대한 약" · "계산 후" · "부분만"). 낱말의 처음에 있을 때만 맞은 것으로 본다
WORD_START = ("의치", "의안", "한약", "산후", "분만")

# 이름만으로 비급여라고 볼 수 있는 묶음 (주사 · MRI · 치과 등은 급여일 수도 있어 넣지 않는다)
SURE_NONPAY = (*PHYSIO5, *SURE_ROOM, "미용", "쌍꺼풀", "지방흡입", "라식", "라섹", "시력교정", "예방접종", "예방주사", "간병")

# ── 급여 ──
SHARE = "외래와 그 처방조제는 합쳐서 통원 1회로 봅니다."
EACH = "연간 한도는 상해 · 질병 각각이고 입원과 통원을 합친 금액입니다."
PICK_YEAR = "연간 한도는 5천만원 이내, 통원 1회 한도는 20만원 이내에서 가입할 때 고른 금액이라 증권을 확인해야 합니다."
PHARMACY = "약국 공제금액은 처방한 병원 종류를 따릅니다."
BURDEN5 = ("공제금액은 최소 공제, 보장대상 의료비의 20%, 보장대상 의료비 × 건강보험 본인부담률 가운데 가장 큰 금액입니다. "
           "건강보험 본인부담률은 영수증의 급여 일부 본인부담금 ÷ (급여 일부 본인부담금 + 공단부담금)이라 영수증이 있어야 정해집니다. "
           "통원의 전액본인부담금(본인부담률 100%)은 보상하지 않습니다.")


def _pay_rules(gen: int, id: str, group: str, keywords: tuple = (), note: str = "", refs: list[dict] | None = None) -> list[dict]:
    """급여 입원 · 통원 · 약 처방 세 줄."""
    if gen == 4:
        inpatient = _refs((SAMSUNG4, "제3조", 24), (G4, "제3조", 1, 3), (SAMSUNG4, "제6조", 29), (G4, "제5조", 5))
        outpatient = _refs((G4, "제3조", 1, 2, 3), (G4, "제5조", 5))
    else:
        inpatient = _refs((G5, "제3조", 1, 3), (G5, "제5조", 6))
        outpatient = _refs((G5, "제3조", 2, 3), (G5, "제5조", 6))
    extra = refs or []
    rows = [_rule(f"g{gen}-{id}-inpatient", gen, "급여", group, extra + inpatient, keywords, "입원", self_pct=20,
                  limit_year=5000 * MAN, self_cap_year=200 * MAN, note=_join(note, EACH, PICK_YEAR))]
    for visit, name, more in (("통원", "outpatient", ""), ("약 처방", "pharmacy", PHARMACY)):
        rows.append(_rule(f"g{gen}-{id}-{name}", gen, "급여", group, extra + outpatient, keywords, visit,
                          self_pct=20 if gen == 4 else None, min_deduct=_tiers(MAN, 2 * MAN), limit_visit=20 * MAN,
                          limit_year=5000 * MAN,
                          note=_join(note, "" if gen == 4 else BURDEN5, SHARE, more, EACH, PICK_YEAR)))
    return copy.deepcopy(rows)


def _join(*parts: str) -> str:
    return " ".join(p for p in parts if p)


# ── 비급여 일반 (4세대 · 5세대 중증 · 5세대 비중증) ──
SEVERE = "산정특례 대상 질환(암 · 뇌혈관 · 심장 · 희귀 · 중증난치질환, 중증화상 · 중증외상, 결핵 등) 치료에만 적용됩니다."
NONSEVERE = "산정특례 대상 질환이 아닌 치료에 적용됩니다."
CAP500 = ("상급종합병원 · 종합병원 입원은 공제금액이 1년 500만원을 넘으면 500만원까지만 공제합니다 "
          "(근골격계 이학요법 · 체외충격파 · 주사료는 빼고 셈).")
ROOM_NOTE = "비급여 병실료의 50%를 보상하되 1일 평균 10만원이 한도입니다 (1일 평균은 비급여 병실료 전체 ÷ 총 입원일수)."


def _nonpay_rules(gen: int, id: str, group: str, pct: int, deduct: int, year: int, about: str, inpatient_note: str,
                  outpatient_note: str, r_in: list, r_out: list, r_limit: list, by_hospital: dict | None = None) -> list[dict]:
    pick = f"연간 한도는 {'5천만원' if year == 5000 * MAN else '1천만원'} 이내, 통원 한도는 20만원 이내에서 가입할 때 고른 금액이라 증권을 확인해야 합니다."
    rows = [
        _rule(f"g{gen}-{id}-inpatient", gen, "비급여", group, r_in + r_limit, (), "입원", self_pct=pct, limit_year=year,
              note=_join(about, inpatient_note, "비급여 병실료는 따로 계산합니다.", EACH, pick), by_hospital=by_hospital),
        _rule(f"g{gen}-{id}-room", gen, "비급여", f"{group} · 상급병실료 차액", r_in + r_limit, ROOM, "입원", self_pct=50,
              limit_day=10 * MAN, limit_year=year, note=_join(about, ROOM_NOTE, EACH, pick)),
    ]
    for visit, name in (("통원", "outpatient"), ("약 처방", "pharmacy")):
        rows.append(_rule(f"g{gen}-{id}-{name}", gen, "비급여", group, r_out + r_limit, (), visit, self_pct=pct,
                          min_deduct=_tiers(deduct), limit_visit=20 * MAN, limit_year=year, limit_count=100,
                          note=_join(about, outpatient_note, SHARE, EACH, pick)))
    return copy.deepcopy(rows)


# ── 비급여 가운데 한도가 따로 있는 치료 ──
TEN = "치료 횟수를 합쳐 처음 10회까지 보장하고, 그 뒤에는 검사로 증상이 나아진 것이 확인될 때만 10회씩 1년 50회까지 보장합니다."
PER_ACT = "입원이든 통원이든 치료 1회마다 공제하고, 하루에 두 종류를 받으면 각각 1회로 봅니다."
PER_SHOT = "입원이든 통원이든 공제하고, 1회 통원(입원)에 주사를 여러 번 맞아도 1회로 봅니다."
PER_MRI = "입원이든 통원이든 공제하고, 여러 부위를 찍으면 부위마다 1회로 봅니다."
SUM = "연간 한도는 상해와 질병을 합친 금액입니다."
CANCER_SHOT = "항암제 · 항생제(항진균제 포함) · 희귀의약품 주사는 여기가 아니라 일반 비급여 규칙으로 보상합니다."
SHOT_PAY = "비급여 주사에만 적용됩니다. 급여 주사는 급여 규칙으로 봅니다."


def _three_rules(gen: int, id: str, tail: str, about: str, physio: tuple, physio_name: str, page: int, shot_pages: tuple,
                 src: str, cap: str = "") -> list[dict]:
    """도수 · 주사 · MRI (4세대 3대 비급여, 5세대 중증 3대 비급여). 입원 · 통원 규칙이 같다."""
    def row(name, group, words, year, count, note, *more):
        return _rule(f"g{gen}-{id}{name}", gen, "비급여", group + tail, _refs((src, "제3조", page, *more)), words, None, self_pct=30,
                     min_deduct=_tiers(3 * MAN), limit_year=year * MAN, limit_count=count, note=_join(about, note, SUM))

    return [row("physio", physio_name, physio, 350, 50, _join(PER_ACT, TEN)),
            row("injection", "주사료", INJECT, 250, 50, _join(SHOT_PAY, PER_SHOT, CANCER_SHOT), *shot_pages),
            row("mri", "자기공명영상진단(MRI · MRA)", MRI, 300, None, _join(PER_MRI, cap))]


# ── 보상하지 않는 것 ──
def _no(gen: int, pay: str, id: str, group: str, keywords: tuple, note: str, refs: list[dict]) -> dict:
    return _rule(f"g{gen}-{id}", gen, pay, group, refs, keywords, covered=False, note=note)


def _exclusions(gen: int) -> list[dict]:
    """비급여 면책. 4세대는 한 특약, 5세대는 중증 · 비중증 특약에 모두 있다."""
    def refs(four: tuple, five: tuple) -> list[dict]:
        return _refs((G4, "제4조", *four)) if gen == 4 else _refs((G5, "제4조", *five))

    use = "급여 부분은 급여 규칙으로 봅니다."
    return [
        _no(gen, "비급여", "no-dental", "치과치료", ("치과", "임플란트", "틀니", "의치", "충치", "치아", "치주", "크라운", "신경치료"),
            _join("비급여 치과치료는 보상하지 않습니다. 안면부 골절로 생긴 의료비는 치아 관련 치료를 빼고 보상합니다.", use), refs((24, 25, 26), (26, 27, 37, 38))),
        _no(gen, "비급여", "no-korean", "한방치료", ("한방", "한의원", "한약", "첩약", "추나", "침치료", "약침"),
            _join("비급여 한방치료는 보상하지 않습니다. 한의사가 아닌 의사의 의료행위는 보상합니다.", use), refs((24, 25, 26), (26, 27, 37, 38))),
        _no(gen, "비급여", "no-vitamin", "영양제 · 비타민제", ("영양제", "비타민", "영양주사", "영양수액"),
            ("영양제 · 비타민제 비용은 보상하지 않습니다. 보상하는 병이나 상해의 치료에 허가 사항대로 쓴 경우 등은 치료 목적으로 보아 보상합니다."
             + ("" if gen == 4 else " 다만 비중증 특약에서는 항암제 · 항생제 · 희귀의약품이 아닌 주사는 치료 목적이어도 보상하지 않습니다.")),
            refs((24, 25, 26), (26, 27, 37, 38))),
        _no(gen, "비급여", "no-supplies", "보조기 · 안경 · 보청기 등 구입", ("안경", "콘택트렌즈", "보청기", "목발", "보조기", "의수족", "의안"),
            "진료 재료의 구입 · 대체 비용은 보상하지 않습니다. 몸에 이식해 기능을 대신하는 것(인공장기 등)은 보상합니다.", refs((24, 25, 26), (26, 27, 37, 38))),
        _no(gen, "비급여", "no-care", "간병비 · 증명료 등", ("간병", "증명서", "진단서"),
            "간병비, 증명료처럼 진료와 무관한 비용은 보상하지 않습니다.", refs((24, 25, 26), (26, 27, 37, 38))),
        _no(gen, "비급여", "no-obesity", "비만(E66)", ("비만", "다이어트", "체중감량"), _join("비급여 비만 치료는 보상하지 않습니다.", use),
            refs((25, 26), (27, 28, 38, 39))),
        _no(gen, "비급여", "no-anal", "직장 · 항문 질환(K60~K62, K64)", ("치질", "치핵", "치루", "치열", "항문"),
            _join("비급여 직장 · 항문 질환 치료는 보상하지 않습니다.", use), refs((25, 26), (27, 28, 38, 39))),
        _no(gen, "비급여", "no-mental", "정신 및 행동장애(F04~F99)",
            ("정신과", "정신및행동장애", "정신건강", "우울증", "조울증", "공황장애", "불안장애", "조현병", "ADHD"),
            "비급여 정신질환 치료는 보상하지 않습니다. 급여는 F04~F09, F20~F29, F30~F39, F40~F48, F51, F90~F98 치료면 급여 규칙으로 보상합니다.",
            refs((25,), (27, 28, 37, 39))),
        _no(gen, "비급여", "no-birth", "임신 · 출산 · 산후기(O00~O99)", BIRTH,
            "비급여 임신 · 출산 · 산후기 의료비는 보상하지 않습니다. 보상하는 상해 때문에 입원 · 통원한 경우는 보상합니다.",
            refs((25, 26), (26, 27, 28, 37, 39))),
        _no(gen, "비급여", "no-fertility", "난임 · 불임 · 보조생식술", FERTILITY,
            _join("비급여 불임검사 · 불임수술 · 보조생식술과 습관성 유산 · 불임 합병증(N96~N98) 의료비는 보상하지 않습니다.", use),
            (_refs((G4, "제4조", 25, 27), (SAMSUNG4, "제4조", 55, 56)) if gen == 4 else refs((), (27, 28, 29, 37, 39, 40)))),
        _no(gen, "비급여", "no-incontinence", "요실금(N39.3, N39.4, R32)", ("요실금",), "요실금은 급여 · 비급여 모두 보상하지 않습니다.",
            refs((25, 26), (27, 28, 38, 39))),
        _no(gen, "비급여", "no-skin", "일상생활에 지장 없는 피부질환 등",
            ("여드름", "탈모", "주근깨", "점제거", "점빼기", "사마귀", "모반", "딸기코", "발기부전", "코골이", "코골음"),
            _join("일상생활에 지장이 없는 경우의 비급여 치료는 보상하지 않습니다. 수면무호흡증(G47.3)은 보상합니다.", use),
            refs((26,), (29, 40))),
        _no(gen, "비급여", "no-cosmetic", "미용 · 외모개선 성형", ("미용", "성형수술", "쌍꺼풀", "지방흡입", "주름", "치아교정", "치과교정", "유방확대", "유방축소"),
            "외모개선 목적의 비급여 치료는 보상하지 않습니다. 유방암 환자의 환측 유방재건술은 보상합니다.", refs((26,), (29, 40))),
        _no(gen, "비급여", "no-vision", "시력교정술", ("시력교정", "라식", "라섹"),
            "안경 · 콘택트렌즈를 대신하는 비급여 시력교정술은 보상하지 않습니다.", refs((26,), (29, 40))),
        _no(gen, "비급여", "no-checkup", "건강검진", ("건강검진", "종합검진"),
            "본인이 원해서 받은 건강검진은 보상하지 않습니다. 검사에서 이상 소견이 나와 추가로 든 의료비는 보상합니다.", refs((27,), (29, 40))),
        _no(gen, "비급여", "no-vaccine", "예방접종", ("예방접종", "예방주사", "백신"),
            "예방접종은 보상하지 않습니다. 파상풍 혈청주사처럼 치료 목적으로 쓰는 예방주사는 보상합니다.", refs((27,), (29, 40))),
        _no(gen, "비급여", "no-abroad", "외국 의료기관", ("해외병원", "외국병원", "해외의료기관", "외국의료기관", "외국에있는"),
            "외국에 있는 의료기관에서 생긴 의료비는 보상하지 않습니다.", refs((24, 25, 26), (26, 27, 29, 37, 38, 39))),
    ]


FERT_NOTE = "급여 의료비 가운데 전액본인부담금과 가입일부터 2년 안에 생긴 의료비는 보상하지 않습니다 (N96~N98)."

RULES: list[dict] = [
    # 4세대 급여
    *_pay_rules(4, "pay", "급여 일반"),
    *_pay_rules(4, "pay-fertility", "난임 · 불임 급여", FERTILITY, FERT_NOTE, _refs((SAMSUNG4, "제4조", 28), (G4, "제4조", 5))),
    _no(4, "급여", "no-pay-birth", "임신 · 출산 · 산후기(O00~O99)", BIRTH,
        "급여라도 임신 · 출산 · 산후기 의료비는 보상하지 않습니다. 보상하는 상해 때문에 입원 · 통원한 경우는 보상합니다.", _refs((SAMSUNG4, "제4조", 28))),
    _no(4, "급여", "no-pay-incontinence", "요실금(N39.3, N39.4, R32)", ("요실금",), "요실금은 급여 · 비급여 모두 보상하지 않습니다.",
        _refs((G4, "제4조", 5))),
    # 4세대 비급여 특약
    *_nonpay_rules(4, "nonpay", "비급여 일반", 30, 3 * MAN, 5000 * MAN, "", "", "통원은 1년에 100회까지입니다.",
                   _refs((G4, "제3조", 19, 20), (SAMSUNG4, "제3조", 49, 50)), _refs((G4, "제3조", 19, 21), (SAMSUNG4, "제3조", 49, 50)),
                   _refs((G4, "제5조", 27))),
    *_three_rules(4, "nonpay-", "", "", PHYSIO, "도수 · 체외충격파 · 증식치료", 22, (23,), G4),
    *_exclusions(4),
    # 5세대 급여
    *_pay_rules(5, "pay", "급여 일반"),
    *_pay_rules(5, "pay-fertility", "난임 · 불임 급여", FERTILITY, FERT_NOTE, _refs((G5, "제4조", 5))),
    *_pay_rules(5, "pay-birth", "임신 · 출산 · 산후기 급여", BIRTH,
                "보험가입일이 분만예정일보다 280일 이상 앞설 때만 급여 일부본인부담금을 보상하고, 아니면 보상하지 않습니다 (단체보험은 예외).",
                _refs((G5, "제4조", 5))),
    _no(5, "급여", "no-pay-incontinence", "요실금(N39.3, N39.4, R32)", ("요실금",), "요실금은 급여 · 비급여 모두 보상하지 않습니다.",
        _refs((G5, "제4조", 6))),
    # 5세대 특약1 (중증)
    *_nonpay_rules(5, "severe", "중증 비급여", 30, 3 * MAN, 5000 * MAN, SEVERE, CAP500, "통원은 1년에 100회까지입니다.",
                   _refs((G5, "제3조", 21, 23)), _refs((G5, "제3조", 21, 23)), _refs((G5, "제5조", 29, 30)),
                   {"상급종합병원": {"self_cap_year": 500 * MAN}}),
    *_three_rules(5, "severe-", " (중증)", SEVERE, PHYSIO5, "근골격계 이학요법(도수 등) · 체외충격파", 24, (25,), G5, CAP500),
    # 5세대 특약2 (비중증)
    *_nonpay_rules(5, "nonsevere", "비중증 비급여", 50, 5 * MAN, 1000 * MAN, NONSEVERE,
                   "의원 · 병원(종합병원 · 상급종합병원 제외) 입원은 1회당 300만원이 한도입니다.",
                   "통원은 하루를 기준으로 공제 · 한도를 적용하고 1년에 100일까지입니다.",
                   _refs((G5, "제3조", 33, 34)), _refs((G5, "제3조", 33, 34)), _refs((G5, "제5조", 40)),
                   {"의원": {"limit_visit": 300 * MAN}, "병원": {"limit_visit": 300 * MAN}}),
    _rule("g5-nonsevere-mri", 5, "비급여", "자기공명영상진단(MRI · MRA) (비중증)", _refs((G5, "제3조", 35)), MRI, None, self_pct=50,
          min_deduct=_tiers(5 * MAN), limit_year=200 * MAN, note=_join(NONSEVERE, PER_MRI, SUM)),
    _no(5, "비급여", "no-nonsevere-physio", "근골격계 이학요법(도수 등) · 체외충격파 (비중증)", PHYSIO5,
        _join(NONSEVERE, "도수치료 같은 근골격계 이학요법과 체외충격파 치료에 든 비용은 모두 보상하지 않습니다."), _refs((G5, "제4조", 37, 38, 39))),
    _no(5, "비급여", "no-nonsevere-injection", "주사료 (비중증)", INJECT,
        _join(NONSEVERE, "항암제 · 항생제 · 희귀의약품이 아닌 비급여 주사는 보상하지 않습니다.", "급여 주사는 급여 규칙으로 봅니다."),
        _refs((G5, "제4조", 37, 38, 39))),
    *_exclusions(5),
]


# ── 찾기 ──
def _norm(text: str) -> str:
    return re.sub(r"[\s·ㆍ・/()\-]", "", text).upper()


def _hit(rule: dict, treatment: str) -> int:
    """맞은 낱말 가운데 가장 긴 것의 길이 (안 맞으면 0)."""
    name, words = _norm(treatment), re.split(r"[\s·ㆍ・/(),\-]+", treatment)
    return max((len(_norm(k)) for k in rule["keywords"]
                if (any(w.startswith(k) for w in words) if k in WORD_START else _norm(k) in name)), default=0)


def _severity(rule: dict) -> bool | None:
    """5세대 비급여 규칙이 산정특례 대상(True) · 아님(False)에만 쓰이는지. 둘 다면 None."""
    return None if "severe" not in rule["id"] else "nonsevere" not in rule["id"]


def by_severe(treatment: str) -> bool:
    """5세대 비급여에서 산정특례 대상인지에 따라 규칙이 갈리는 치료인가."""
    return {_severity(r) for r in lookup(5, treatment, None, "비급여")} >= {True, False}


def by_visit(treatment: str, pay: str | None = None) -> bool:
    """입원인지 통원인지에 따라 규칙이 갈리는 치료인가."""
    def ids(gen: int, visit: str) -> set[str]:
        return {r["id"] for r in lookup(gen, treatment, visit, pay_of(treatment) or pay)}
    return any(ids(g, "입원") != ids(g, "통원") for g in (4, 5))


def per_day(treatment: str) -> bool:
    """입원 일수를 알아야 계산되는 치료인가 (상급병실료)."""
    return any(r["limit_day"] for g in (4, 5) for r in lookup(g, treatment, "입원", "비급여"))


def pay_of(treatment: str | None) -> str | None:
    """치료 이름만으로 급여 · 비급여가 확실할 때만 돌려준다."""
    if not treatment:
        return None
    name = _norm(treatment)
    if "비급여" in name:
        return "비급여"
    if "급여" in name:
        return "급여"
    if any(w in name for w in NOT_SPECIAL):
        return None
    return "비급여" if any(_norm(w) in name for w in SURE_NONPAY) else None


def lookup(generation: int, treatment: str | None = None, visit: str | None = None, pay: str | None = None,
           severe: bool | None = None) -> list[dict]:
    """맞는 규칙들. 급여 · 비급여마다 전용 규칙이 있으면 그것만, 없으면 일반 규칙.

    급여인지 비급여인지 모르면 둘 다 돌려준다. 5세대 비급여는 중증 · 비중증 규칙이 함께 나오고,
    산정특례 대상인지(severe) 알면 그쪽만 나온다.
    """
    pay = pay or pay_of(treatment)
    rows = [r for r in RULES if r["generation"] == generation and pay in (None, r["pay"])
            and (visit is None or r["visit"] in (None, visit)) and (severe is None or _severity(r) in (None, severe))]
    name = _norm(treatment or "")
    out = []
    for kind in ("급여", "비급여"):
        same = [r for r in rows if r["pay"] == kind]
        special = []
        if name and not any(w in name for w in NOT_SPECIAL):
            best = max((_hit(r, treatment) for r in same), default=0)  # "비타민 주사"는 주사보다 비타민이 더 길게 맞는다
            special = [r for r in same if best and _hit(r, treatment) == best]
        out += special or [r for r in same if not r["keywords"]]
    return copy.deepcopy(out)
