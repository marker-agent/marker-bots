"""답을 내보내기 전에 코드로 확인하기 (LLM 없음, 파이썬 기본 기능만).

- 근거 번호 [n]이 실제로 본 조각인가, 근거가 하나라도 있나
- 답 속 금액 · % · 횟수가 계산기 · 규칙표 · 근거 조각 · 사용자가 말한 값에 있나
- 보장받는 비율과 본인이 내는 비율이 바뀌지 않았나
- 계산해야 할 금액이 답에 다 들어 있나, 계산할 수 없는데 받을 금액을 말하지 않나
"""

from __future__ import annotations

import re

CITE = re.compile(r"\[(\d+(?:\s*,\s*\d+)*)\]")
_NUM = r"\d[\d,]*(?:\.\d+)?"
# "1천5백" · "3백50" · "2,000"처럼 만 앞이나 원 앞에 오는 수
_PART = rf"(?:({_NUM})\s*천\s*)?(?:({_NUM})\s*백\s*)?(?:({_NUM})\s*십\s*)?({_NUM})?"
MONEY = re.compile(rf"(?:({_NUM})\s*억\s*)?(?:{_PART}\s*만\s*)?{_PART}\s*원")
PERCENT = re.compile(r"(\d+(?:\.\d+)?)\s*(?:%|퍼센트)")
COUNT = re.compile(r"(\d+)\s*(?:회|번)(?!째|호)")
NOTHING = re.compile(r"돌려받(?:을|는|으실) (?:금액|돈)[이은]? ?(?:없|0)|(?:보상|보장|지급|환급|돌려받)[^.,\n]{0,10}(?:않|없|못|안 )|안 (?:돼|되|나와)")
PROMISE = re.compile(r"받(?:을 수|으실 수) 있|받(?:아요|으세요|습니다|게)|(?:보상|지급|환급|보장)(?:해|돼|되|합|됩|받)|돌려(?:줘|드)|나와요|나옵니다")
LIMIT = re.compile(r"한도|까지|이내|최대")
# 금액 바로 뒤 · 바로 앞의 말로 받는 돈인지 내는 돈인지 본다
GET_AFTER = re.compile(r"(?:을|를|은|는|이|가)?\s*(?:정도 |모두 |다 )?(?:돌려받|환급|받[을으아]|보상받|지급)")
GET_BEFORE = re.compile(r"(?:돌려받(?:는|을|으실)|환급(?:받는|받을)?|받을|받으실) ?(?:금액|돈|보험금|액)?[은는이가]? ?(?:약 )?$")
OWN_AFTER = re.compile(r"(?:을|를|은|는|이|가)?\s*(?:본인이|직접|본인)?\s*(?:부담|내야|내셔야)")
OWN_BEFORE = re.compile(r"(?:본인이? ?부담(?:하는|할|금)?|자기부담금?) ?(?:금액|돈)?[은는이가]? ?(?:약 )?$")

# 비율 바로 뒤 · 바로 앞의 말로 보장받는 비율인지 본인이 내는 비율인지 본다
_PCT = r"(\d+(?:\.\d+)?)\s*(?:%|퍼센트)"
COVER_PCT = re.compile(_PCT + r"(?:에 해당하는 금액)?[를을만가이는은]?\s*(?:까지 )?(?:보장|보상|지급|환급|돌려)(?!\S{0,3}\s?않)")
OWN_PCT = re.compile(_PCT + r"(?:에 해당하는 금액)?[를을만가이는은]?\s*(?:본인이? |직접 )?(?:부담|공제|내야|내셔야|빼)|자기부담[률금]?[은이]?\s*" + _PCT)


def _f(s: str | None) -> float:
    return float(s.replace(",", "")) if s else 0.0


def money(text: str) -> set[int]:
    """글 속 금액(원). "15만 원" · "3만 5천원" · "5천만원" · "105,000원" · "1억 원"."""
    return {won for won, _, _ in _money_at(text)}


def _money_at(text: str) -> list[tuple[int, int, int]]:
    """(금액, 시작 자리, 끝 자리)"""
    out = []
    for m in MONEY.finditer(text):
        if any(m.groups()):
            eok, *parts = map(_f, m.groups())
            man, won = (a * 1000 + b * 100 + c * 10 + d for a, b, c, d in (parts[:4], parts[4:]))
            out.append((round(eok * 100_000_000 + man * 10_000 + won), m.start(), m.end()))
    return out


def percents(text: str) -> set[float]:
    return {float(x) for x in PERCENT.findall(text)}


def counts(text: str) -> set[int]:
    return {int(x) for x in COUNT.findall(text)}


def cited(text: str) -> list[int]:
    return [int(n) for group in CITE.findall(text) for n in group.split(",")]


def known_numbers(sources: list[dict], calcs: list[dict], rules: list[dict], user_text: str, slots: dict) -> dict:
    """답에 써도 되는 숫자."""
    texts = [user_text, *(s["text"] for s in sources), *(r.get("note") or "" for r in rules),
             *(step for c in calcs for case in c["cases"] for step in case["steps"])]
    won = set().union(*map(money, texts))
    pct = set().union(*map(percents, texts))
    cnt = {1} | set().union(*map(counts, texts))
    for r in rules:
        for part in (r, *(r.get("by_hospital") or {}).values()):
            won |= {part.get(k) for k in ("limit_visit", "limit_day", "limit_year", "self_cap_year")}
        won |= set((r.get("min_deduct") or {}).values())
        cnt.add(r.get("limit_count"))
        if r.get("self_pct") is not None:
            pct |= {float(r["self_pct"]), float(100 - r["self_pct"])}
    for c in calcs:
        for case in c["cases"]:
            won |= {case["refund"], case["self"]}
    for i in slots.get("items") or []:
        won.add(i.get("amount"))
        cnt.add(i.get("count"))
    return {"won": won - {None}, "pct": pct, "cnt": cnt - {None}}


def _promises(sentence: str, limits: set[int]) -> bool:
    """받을 금액을 약속하는 문장인가. "1회 20만원까지 보상해요"처럼 규칙표의 한도를 말하는 것은 뺀다."""
    said = money(sentence)
    if not said or not PROMISE.search(sentence) or NOTHING.search(sentence):
        return False
    return not (LIMIT.search(sentence) and said <= limits)


def total(calcs: list[dict]) -> dict | None:
    """함께 받는 서로 다른 치료의 합계 {"refund", "self", "amount"}. 경우를 나눈 결과(세대 · 급여 여부 · 병원 종류)는 더하지 않는다."""
    if len(calcs) < 2 or any(not c["ok"] or len(c["cases"]) != 1 for c in calcs):
        return None
    if len({c["item"] for c in calcs}) < len(calcs) or len({c["generation"] for c in calcs}) > 1:
        return None
    return {"refund": sum(c["cases"][0]["refund"] for c in calcs), "self": sum(c["cases"][0]["self"] for c in calcs),
            "amount": sum(c["amount"] * c["count"] for c in calcs)}


def _swapped(text: str, calcs: list[dict], slots: dict) -> list[int]:
    """돌려받는다고 쓴 금액이 본인 부담이거나 낸 금액이고, 본인이 낸다고 쓴 금액이 돌려받을 금액인 것."""
    cases = [case for c in calcs for case in c["cases"]]
    if not cases:
        return []
    refund, own = {c["refund"] for c in cases}, {c["self"] for c in cases}
    paid = {i.get("amount") for i in slots.get("items") or []}
    if both := total(calcs):
        refund, own, paid = refund | {both["refund"]}, own | {both["self"]}, paid | {both["amount"]}
    bad = set()
    for won, start, end in _money_at(text):
        before, after = text[max(0, start - 20):start], text[end:end + 25]
        if NOTHING.search(text[start:end + 25]):
            continue
        if (GET_AFTER.match(after) or GET_BEFORE.search(before)) and won in (own | paid) - refund:
            bad.add(won)
        if (OWN_AFTER.match(after) or OWN_BEFORE.search(before)) and won in refund - own - paid:
            bad.add(won)
    return sorted(bad)


def _swapped_pct(text: str, rules: list[dict]) -> list[float]:
    """내가 내는 비율을 보장받는다고 쓰거나, 보장받는 비율을 내가 낸다고 쓴 것 (예: 자기부담률 20%인데 "20%를 보장")."""
    own = {float(r["self_pct"]) for r in rules if r.get("self_pct") is not None}
    cover = {100 - p for p in own}
    said_cover = {float(m[1]) for m in COVER_PCT.finditer(text)}
    said_own = {float(m[1] or m[2]) for m in OWN_PCT.finditer(text)}
    return sorted((said_cover & own - cover) | (said_own & cover - own))


def problems(text: str, sources: list[dict], calcs: list[dict], rules: list[dict], user_text: str, slots: dict,
             must: list[dict] = ()) -> list[str]:
    """어긋난 점 목록. 비어 있으면 그대로 내보낸다. must: 답에 꼭 있어야 하는 계산 결과."""
    out = []
    nums = cited(text)
    if not nums:
        out.append("근거 번호가 없어요. 문장 끝에 [번호]를 붙여야 해요.")
    if bad := sorted({n for n in nums if not 1 <= n <= len(sources)}):
        out.append(f"없는 근거 번호예요: {bad}")
    ok = known_numbers(sources, [*calcs, *must], rules, user_text, slots)
    said = money(text)
    ok["won"] |= set((total(list(must)) or {}).values())
    if bad := sorted(said - ok["won"] - {0}):
        out.append("계산기 · 규칙표 · 근거에 없는 금액이에요: " + ", ".join(f"{n:,}원" for n in bad))
    if bad := sorted(percents(text) - ok["pct"]):
        out.append("규칙표 · 근거에 없는 비율이에요: " + ", ".join(f"{n:g}%" for n in bad))
    if bad := sorted(counts(text) - ok["cnt"]):
        out.append("규칙표 · 근거에 없는 횟수예요: " + ", ".join(f"{n}회" for n in bad))
    lost = {case["refund"] for c in must for case in c["cases"]} - said
    if NOTHING.search(text):
        lost -= {0}
    if lost:
        out.append("답에 빠진 계산 결과예요: " + ", ".join(f"{n:,}원" for n in sorted(lost)))
    if swapped := _swapped(text, list(must) or calcs, slots):
        out.append("돌려받을 금액과 본인이 내는 금액이 바뀌었어요: " + ", ".join(f"{n:,}원" for n in swapped))
    if swapped := _swapped_pct(text, rules):
        out.append("보장받는 비율과 본인이 내는 비율이 바뀌었어요: " + ", ".join(f"{p:g}%" for p in swapped))
    if must and not any(c["ok"] for c in must):  # 계산할 수 없는데 받을 금액을 말함
        if all("보상하지 않" in c["reason"] for c in must) and not NOTHING.search(text):
            out.append("보상하지 않는 치료라고 분명히 알려야 해요.")
        limits = set().union(*(known_numbers([], [], [r], "", {})["won"] for r in rules)) if rules else set()
        if any(_promises(s, limits) for s in re.split(r"(?<=[.!?])\s|\n", text)):
            out.append("계산할 수 없는 금액인데 돌려받을 금액을 말했어요: " + " / ".join(dict.fromkeys(c["reason"] for c in must)))
    return out
