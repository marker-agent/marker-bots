"""돌려받을 금액 계산기. LLM 없이 규칙 한 줄(coverage.py의 Rule)과 낸 금액으로만 계산한다.

파이썬 기본 기능만 쓰고, 돈은 모두 정수(원)로 다룬다.

계산 순서 (표준약관 4세대 2021.7.1 시행본 · 5세대 2026.5.6 시행본):
    1. 공제: 자기부담률로 나온 금액과 최소 공제금액 중 큰 금액을 1회마다 뺀다 (제3조 <표1> "… 중 큰 금액")
    2. 병실료는 1일 평균 한도 × 입원 일수, 나머지는 1회 한도: 공제하고 남은 금액에 적용한다 (제5조 "통원 1회당 … 한도 내에서 보상")
    3. 횟수 한도 (특별약관 제3조 (3) "50회까지 보상")
    4. 1년 자기부담 상한: 넘은 만큼 더 돌려준다 (기본형 제5조 ④ "초과금액은 제1항의 한도내에서 보상")
    5. 남은 1년 한도: 이미 받은 보험금을 뺀 만큼까지만 (제5조 ①, 특별약관 제3조 (3) "350만원 이내에서")

약관에 없어서 정한 것 (가정):
    - 원 미만: 약관에 처리 방법이 없다. 자기부담을 올림해서 돌려받을 금액이 실제보다 크게 나오지 않게 한다.
    - 1~3번을 하는 차례: 약관은 각각의 한도만 정한다. 공제한 뒤의 보상 금액에 한도를 거는 것으로 읽었다.
    - 올해 이미 쓴 횟수와 이미 낸 자기부담은 받지 않으므로 0으로 본다.
"""

from __future__ import annotations

NO_CAP_VISITS = ("통원", "약 처방")  # 1년 자기부담 상한은 입원에만 있다
TIERS = ("의원", "병원", "상급종합병원")
SAME_TIER = {"종합병원": "상급종합병원"}  # 약관 <표1>에서 종합병원은 상급종합병원과 공제금액이 같다


def _won(n: int) -> str:
    return f"{n:,}원"


def _is_int(v) -> bool:
    return isinstance(v, int) and not isinstance(v, bool)


def _fail(rule: dict, reason: str) -> dict:
    return {"ok": False, "reason": reason, "cases": [], "rule_id": rule.get("id", "")}


def _hospitals(rule: dict, hospital: str | None) -> list[tuple[str | None, int, dict]]:
    """(병원 종류, 최소 공제금액, 그 병원에 맞춘 규칙) 목록. 병원 종류를 모르면 모두 돌려준다."""
    table, by = rule.get("min_deduct") or {}, rule.get("by_hospital") or {}
    if not table and not by:
        return [(hospital, 0, rule)]
    key = SAME_TIER.get(hospital, hospital)
    known = key in TIERS
    return [(hospital if known else t, table.get(t, 0), {**rule, **by.get(t, {})}) for t in ([key] if known else TIERS)]


def _one(rule: dict, amount: int, min_deduct: int, count: int, paid: int, days: int | None) -> dict:
    pct, total = rule["self_pct"], amount * count
    each = "1회에 " if count > 1 else ""
    steps = [f"낸 금액은 {_won(amount)}이에요." if count == 1
             else f"1회에 {_won(amount)}씩 {count}번, 모두 {_won(total)}을 냈어요."]

    # 1. 공제
    by_pct = (amount * pct + 99) // 100  # 원 미만 올림 (가정)
    deduct = min(amount, max(by_pct, min_deduct))
    if min_deduct > by_pct:
        steps.append(f"본인이 부담하는 {pct}%는 {_won(by_pct)}인데, 최소 공제금액 {_won(min_deduct)}이 더 커서 {_won(min_deduct)}을 빼요.")
    elif min_deduct:
        steps.append(f"본인이 부담하는 {pct}%인 {_won(by_pct)}이 최소 공제금액보다 작지 않아서 {_won(by_pct)}을 빼요.")
    else:
        steps.append(f"본인이 부담하는 {pct}%인 {_won(by_pct)}을 빼요.")
    pay = amount - deduct
    if pay == 0:
        steps.append(f"{each}낸 금액이 공제금액보다 많지 않아서 돌려받을 금액이 없어요.")
    else:
        steps.append(f"{each}남는 금액은 {_won(pay)}이에요.")

    # 2. 1일 평균 한도 (병실료) · 1회 한도
    if rule.get("limit_day") and pay > rule["limit_day"] * days:
        pay = rule["limit_day"] * days
        steps.append(f"하루 평균 한도가 {_won(rule['limit_day'])}이라, {days}일이면 {_won(pay)}까지만 돌려받아요.")
    cap = rule.get("limit_visit")
    if cap is not None and pay > cap:
        pay = cap
        steps.append(f"1회 한도가 {_won(cap)}이라 {_won(cap)}까지만 돌려받아요.")

    # 3. 횟수 한도
    times, max_count = count, rule.get("limit_count")
    if max_count is not None and count > max_count:
        times = max_count
        steps.append(f"1년에 {max_count}번까지만 보상해서 {count - max_count}번은 빠져요.")
    refund = pay * times
    if count > 1 and pay:
        steps.append(f"{_won(pay)}씩 {times}번이면 {_won(refund)}이에요.")

    # 4. 1년 자기부담 상한 (입원)
    self_cap = rule.get("self_cap_year")
    if self_cap is not None and rule.get("visit") not in NO_CAP_VISITS and deduct * times > self_cap:
        extra = deduct * times - self_cap
        refund += extra
        steps.append(f"1년 자기부담 상한이 {_won(self_cap)}이라, 넘은 {_won(extra)}을 더 돌려받아요.")

    # 5. 남은 1년 한도
    year = rule.get("limit_year")
    if year is not None:
        left = max(0, year - paid)
        if refund > left:
            refund = left
            used = f"에서 올해 이미 받은 {_won(paid)}을 빼면 {_won(left)}이 남아서" if paid else "이라"
            steps.append(f"1년 한도 {_won(year)}{used} {_won(left)}까지만 돌려받아요." if left
                         else f"1년 한도 {_won(year)}을 이미 다 써서 더 돌려받을 금액이 없어요.")

    steps.append(f"돌려받을 금액은 {_won(refund)}, 본인이 부담하는 금액은 {_won(total - refund)}이에요.")
    return {"refund": refund, "self": total - refund, "steps": steps}


def refund(rule: dict, amount: int, hospital: str | None = None, count: int = 1, paid_this_year: int = 0,
           days: int | None = None) -> dict:
    """규칙 한 줄로 돌려받을 금액을 계산한다.

    amount: 통원 1회 또는 입원 1건에 낸 금액. count가 2 이상이면 같은 금액으로 count번
    days: 입원 일수. 1일 평균 한도가 있는 병실료에만 쓴다
    hospital을 모르면 cases에 병원 종류별로 나눠 준다 (결과가 같으면 하나로 합친다)
    """
    if not rule.get("covered"):
        return _fail(rule, "약관에서 보상하지 않는 항목이라 돌려받을 금액이 없어요.")
    if rule.get("self_pct") is None:
        return _fail(rule, "자기부담률이 약관만으로 정해지지 않아 금액을 계산할 수 없어요.")
    if not _is_int(amount) or amount <= 0:
        return _fail(rule, "낸 금액은 0원보다 큰 숫자여야 해요.")
    if not _is_int(count) or count <= 0:
        return _fail(rule, "횟수는 1번 이상이어야 해요.")
    if not _is_int(paid_this_year) or paid_this_year < 0:
        return _fail(rule, "올해 이미 받은 보험금은 0원 이상이어야 해요.")

    if rule.get("limit_day") and not (_is_int(days) and days > 0):
        return _fail(rule, "병실료는 하루 평균 한도가 있어서 입원 일수를 알아야 계산할 수 있어요.")

    choices = _hospitals(rule, hospital)
    merged: list[tuple[list, dict]] = []  # (병원 종류들, 결과). 계산 과정까지 같으면 합친다
    for name, min_deduct, fitted in choices:
        result = _one(fitted, amount, min_deduct, count, paid_this_year, days)
        same = next((names for names, r in merged if r == result), None)
        if same is None:
            merged.append(([name], result))
        else:
            same.append(name)
    cases = []
    for names, result in merged:
        every = len(choices) > 1 and len(names) == len(choices)  # 어느 병원이든 같음
        label = None if every or names == [None] else " · ".join(names)
        cases.append({"hospital": label, **result})
    return {"ok": True, "reason": "", "cases": cases, "rule_id": rule.get("id", "")}
