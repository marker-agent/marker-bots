"""LLM 없이 코드로 정하는 것: 앞 정보와 합치기 · 답할 수 있는 질문인지 · 되묻기 · 세대 정하기.

파이썬 기본 기능만 쓴다 (키 · 라이브러리 없이 테스트).
"""

from __future__ import annotations

import calendar
from datetime import date

MAX_ASK = 2  # 질문 하나에 되묻는 횟수
MAX_CASES = 4  # 정보가 끝내 없을 때 나눠 답하는 경우 수
SUPPORTED = (4, 5)  # 약관을 색인한 세대

# 세대별 판매 시작일. 다음 세대 시작 전날까지가 그 세대
GEN_START = {1: date(1999, 1, 1), 2: date(2009, 10, 1), 3: date(2017, 4, 1), 4: date(2021, 7, 1), 5: date(2026, 5, 6)}
RENEW_YEARS = 5  # 4세대는 5년마다 재가입하고, 그때 파는 상품(5세대)으로 바뀐다

# ── 질문 종류 ──
IN_SCOPE = ("coverage", "amount", "claim", "general")  # 보장 여부 · 받을 금액 · 청구 방법 · 실손 일반
OUT_REPLY = {
    "premium": "보험료는 나이 · 성별 · 회사마다 달라 약관만으로는 답변드리기 어렵습니다. 가입한 보험사나 보험다모아에서 확인해 주세요.",
    "recommend": "어떤 상품이 좋은지, 갈아타는 게 나은지 같은 추천은 답변드리기 어렵습니다. 대신 세대별 보장 차이는 알려드릴 수 있어요.",
    "other_insurance": "실손보험이 아닌 다른 보험은 답변드리기 어렵습니다. 지금은 실손보험만 안내하고 있어요.",
    "secret": "봇의 내부 설정이나 다른 사람의 정보는 답변드리기 어렵습니다.",
    "off_topic": "저는 실손보험 안내 챗봇이라 그 내용은 답변드리기 어렵습니다. 실손보험에 대해 궁금한 점을 물어봐 주세요.",
    "greeting": "안녕하세요, 실손보험 안내 챗봇이에요. 보장 여부, 받을 금액, 청구 방법을 물어봐 주세요.",
}
KINDS = (*IN_SCOPE, *OUT_REPLY)

# 종류별로 꼭 필요한 정보
NEEDS = {"coverage": ("generation", "treatment", "severe"), "amount": ("generation", "treatment", "visit", "pay", "severe", "days", "amount")}
GEN_ONLY = ("coverage", "amount", "general")  # 다루지 않는 세대면 답하지 않는 종류 (청구 방법은 알림을 붙여 답한다)
VISITS = ("입원", "통원", "약 처방")
PAYS = ("급여", "비급여")

# 새 질문이 와도 남기는 가입 정보 / 질문마다 새로 채우는 정보
PROFILE = ("join_year", "join_month", "join_day", "generation", "switched", "switch_year", "switch_month", "renewed", "company")
# topic: 치료 이름 대신 말한 병 · 상황, severe: 산정특례 대상인가, days: 입원 일수
QUESTION = ("topic", "visit", "pay", "hospital", "severe", "days")


def clean(value):
    """LLM이 빈 값을 "None" · "null" 같은 글자로 주는 일이 있어 None으로 바꾼다."""
    if isinstance(value, str) and value.strip().lower() in ("", "none", "null", "모름", "없음"):
        return None
    return value


# ── 앞 정보와 합치기 ──
def merge_items(old: list[dict], new: list[dict]) -> list[dict]:
    """치료와 한 번에 낸 금액 · 횟수를 앞 정보에 합친다.

    - 앞에서 말한 치료면 금액 · 횟수를 바꾼다. 한 말에 같은 치료가 두 번 나오면 따로 받은 것이라 둘 다 둔다
    - 이름 없이 금액만 오면: 금액이 빈 치료 → 하나뿐인 치료의 금액 바꾸기("20만 원이면요?") → 이름 없는 채로 두기
    """
    items = [dict(i) for i in old]
    used: list[dict] = []  # 이번 말에서 이미 채운 것

    def free(ok) -> dict | None:
        return next((i for i in items if ok(i) and not any(i is u for u in used)), None)

    for n in new:
        name, amount, count = clean(n.get("name")), clean(n.get("amount")), clean(n.get("count"))
        if name is None and amount is None:
            if count is not None and len(items) == 1:  # 횟수만 말함
                items[0]["count"] = count
            continue
        if name is not None:
            # 이름이 없는 것: 금액을 먼저 말하고 치료를 나중에 말한 경우
            same = free(lambda i: i["name"] == name) or free(lambda i: i["name"] is None)
        else:
            empty = [i for i in items if i["amount"] is None]
            same = empty[0] if len(empty) == 1 else free(lambda i: True) if len(items) == 1 else None
            if same is None and len(items) == 1:  # "도수치료 한 번은 15만원, 한 번은 10만원"
                name = items[0]["name"]
        if same is None:
            same = {"name": name, "amount": amount, "count": count}
            items.append(same)
        else:
            same["name"] = same["name"] or name
            same["amount"] = amount if amount is not None else same["amount"]
            same["count"] = count if count is not None else same.get("count")
        used.append(same)
    return items


def is_reply(slots: dict, new: dict, turn: str, pending: bool) -> bool:
    """되묻기에 대한 답인가. 되묻는 중에 다른 것을 물으면(종류나 치료가 달라짐) 답이 아니라 새로 물은 것이다."""
    if not pending or turn == "new":
        return False
    if turn == "reply":
        return True
    kinds, before = set(new.get("kinds") or []), set(slots.get("kinds") or [])
    names, known = ({i.get("name") for i in x.get("items") or [] if clean(i.get("name"))} for x in (new, slots))
    return (not kinds or kinds == before) and (not known or names <= known)


def merge(slots: dict, new: dict, turn: str, pending: bool) -> dict:
    """이번 말에서 뽑은 정보(new)를 앞 정보(slots)에 합친다.

    turn: reply(되묻기에 대한 답) · followup(앞 질문에 이어진 질문) · new(새 질문)
    pending: 바로 앞에서 봇이 되물었는지
    """
    new = {k: clean(v) for k, v in new.items()}
    reply = is_reply(slots, new, turn, pending)
    out = {k: slots.get(k) for k in PROFILE}
    if turn != "new":
        out |= {k: slots.get(k) for k in QUESTION}
    if new.get("join_year") is not None and new["join_year"] != out["join_year"]:
        # 가입 연도를 고쳐 말하면 앞의 달 · 날 · 세대는 버린다
        out |= {"join_month": None, "join_day": None, "generation": None}
    if new.get("generation") is not None and new["generation"] != out["generation"] and new.get("join_year") is None:
        # 세대를 직접 말하면 앞의 가입일보다 그 말을 따른다
        out |= {k: None for k in ("join_year", "join_month", "join_day", "switched", "switch_year", "switch_month", "renewed")}
    switch = {k: new[k] for k in ("switched", "switch_year", "switch_month") if new.get(k) is not None}
    if reply and out["switch_year"] and set(switch) == {"switched"} and new.get("generation") is None:
        # 전환한 때를 이미 아는데 "네/아니요"가 오면 그 뒤의 재가입을 물은 것에 대한 답이다
        out["renewed"] = switch["switched"]
        new = {**new, "switched": None}
    elif switch.get("switched") is not False and any(out[k] != v for k, v in switch.items()):
        # 전환했다고 새로 알려 주면 앞에서 말한 세대는 옛 세대다
        out |= {"generation": None, "renewed": None}
        if switch.get("switch_year") not in (None, out["switch_year"]):
            out["switch_month"] = None
    for k in (*PROFILE, *QUESTION):
        if new.get(k) is not None:
            out[k] = new[k]
        out.setdefault(k, None)
    out["items"] = merge_items(slots.get("items", []) if turn != "new" else [], new.get("items") or [])
    kinds = [k for k in new.get("kinds") or [] if k in KINDS]
    # LLM 칸 이름은 가입 시기(join_date), 여기서는 세대를 정하는 데 쓰므로 generation
    unknown = {"generation" if u == "join_date" else u for u in new.get("unknown") or []}
    if reply:  # 되묻기에 답한 말은 질문 종류를 바꾸지 않는다
        out["kinds"] = slots.get("kinds") or kinds
        out["unknown"] = sorted({*slots.get("unknown", []), *unknown})
        out["no_more"] = bool(new.get("no_more"))
    else:
        out["kinds"] = kinds or (slots.get("kinds", []) if turn != "new" else []) or ["off_topic"]
        out["unknown"] = sorted(unknown)
        out["no_more"] = False
    return out


# ── 답할 수 있는 질문인가 ──
def split_kinds(kinds: list[str]) -> tuple[list[str], list[str]]:
    """(답할 종류, 답하지 않는 종류). 다른 말과 같이 온 인사는 뺀다."""
    inside = [k for k in kinds if k in IN_SCOPE]
    outside = [k for k in kinds if k in OUT_REPLY]
    if len(inside) + len(outside) > 1:
        outside = [k for k in outside if k != "greeting"]
    return inside, outside


def out_text(outside: list[str]) -> str:
    return "\n\n".join(OUT_REPLY[k] for k in dict.fromkeys(outside))


# ── 세대 정하기 ──
def _span(year: int, month: int | None, day: int | None) -> tuple[date, date] | None:
    """아는 만큼의 날짜 범위. 없는 날짜면 None."""
    try:
        if month is None:
            return date(year, 1, 1), date(year, 12, 31)
        if day is None:
            return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])
        return date(year, month, day), date(year, month, day)
    except (ValueError, TypeError, calendar.IllegalMonthError):
        return None


def _gens(span: tuple[date, date], today: date) -> set[int]:
    lo, hi = span[0], min(span[1], today)
    if lo > today:  # 아직 오지 않은 날짜
        return set()
    out = set()
    for g, start in GEN_START.items():
        nxt = GEN_START.get(g + 1, date.max)
        if start <= hi and lo < nxt:
            out.add(g)
    return out


def _plus_years(d: date, years: int) -> date:
    try:
        return d.replace(year=d.year + years)
    except ValueError:  # 2월 29일
        return d.replace(year=d.year + years, day=28)


def _maybe_renewed(found: set[int], span: tuple[date, date], today: date) -> bool:
    """4세대로 든 지 5년이 지나 5세대로 재가입됐을 수 있다."""
    return 4 in found and _plus_years(max(span[0], GEN_START[4]), RENEW_YEARS) <= today


def _switch_gens(slots: dict, today: date) -> set[int]:
    """전환 · 재가입한 날짜로 본 세대. 날짜를 모르면 빈 집합."""
    if not (slots.get("switched") and slots.get("switch_year")):
        return set()
    span = _span(slots["switch_year"], slots.get("switch_month"), None)
    found = _gens(span, today) if span else set()
    if found and slots.get("renewed") is not False and _maybe_renewed(found, span, today):
        return {5} if slots.get("renewed") else found | {5}
    return found


def generations(slots: dict, today: date) -> list[int]:
    """가능한 세대 목록. 하나면 정해진 것이고, 비어 있으면 모르는 것이다."""
    switched, by_switch = slots.get("switched"), _switch_gens(slots, today)
    said = slots.get("generation")
    if said in GEN_START and (not by_switch or said in by_switch):  # 전환한 날짜와 안 맞으면 옛 세대를 말한 것
        return [said]
    if switched and slots.get("switch_year"):  # 전환 · 재가입했으면 그 날짜가 기준
        return sorted(by_switch)
    if not slots.get("join_year"):
        return []
    span = _span(slots["join_year"], slots.get("join_month"), slots.get("join_day"))
    if span is None:
        return []
    found = _gens(span, today)
    if switched and found:  # 언제 바꿨는지는 모름: 처음 세대보다 뒤
        later = {g for g in GEN_START if g > min(found) and GEN_START[g] <= today}
        return sorted(later or found)
    if switched is None and _maybe_renewed(found, span, today):
        found.add(5)
    return sorted(found)


# ── 되묻기 ──
def _pay_known(slots: dict, pay_of) -> bool:
    """급여인지 비급여인지 안다: 직접 말했거나 치료 이름만으로 모두 정해진다."""
    names = [i["name"] for i in slots.get("items", []) if i["name"]]
    return slots.get("pay") in PAYS or bool(names) and all(pay_of(n) for n in names)


def _no(name: str) -> None:
    return None


def _yes(name: str, pay: str | None) -> bool:
    return True


FEE = "진료비"  # 치료 이름도 병도 모를 때 쓰는 이름 (규칙표에서 일반 규칙이 나온다)


def words(slots: dict) -> list[str]:
    """규칙표에서 찾을 말: 치료 이름들. 하나도 없으면 병 · 상황, 그것도 없으면 "진료비"."""
    return [i["name"] for i in slots.get("items", []) if i["name"]] or [slots.get("topic") or FEE]


def _treatment_known(slots: dict) -> bool:
    """치료 이름이 없어도 답할 수 있나. 보장 질문은 병 · 상황을 말했으면, 금액 질문은 일반 규칙을 고를 수 있으면 된다."""
    if any(i["name"] for i in slots.get("items", [])):
        return True
    if "amount" in slots["kinds"]:  # 비급여는 치료마다 규칙이 달라, 답에 어떤 치료면 달라지는지 붙인다 (agent.UNNAMED)
        return slots.get("pay") == "급여" or slots.get("pay") == "비급여" and slots.get("visit") in VISITS
    return bool(slots.get("topic"))


def _visit_matters(slots: dict, by_visit) -> bool:
    """입원인지 통원인지에 따라 규칙이 달라지나 (체외충격파처럼 같으면 묻지 않는다)."""
    return any(by_visit(w, slots.get("pay")) for w in words(slots))


def _ask_severe(slots: dict, today: date, pay_of, by_severe) -> bool:
    """산정특례 대상인지 물어야 하나: 5세대이고, 비급여일 수 있고, 대상인지에 따라 규칙이 갈리는 치료."""
    if slots.get("severe") is not None or slots.get("pay") == "급여" or generations(slots, today) != [5]:
        return False
    named = any(i["name"] for i in slots.get("items", []))
    if not named and not ("amount" in slots["kinds"] and slots.get("pay") == "비급여"):
        return False
    return any(pay_of(w) != "급여" and by_severe(w) for w in words(slots))


def missing(slots: dict, today: date, pay_of=_no, by_severe=_no, per_day=_no, by_visit=_yes) -> list[str]:
    """없으면 답이 달라지는 정보. 뒤의 넷은 치료 이름을 받는 규칙표 함수 (coverage.pay_of · by_severe · per_day · by_visit)."""
    needs = dict.fromkeys(n for k in slots["kinds"] for n in NEEDS.get(k, ()))
    items = slots.get("items", [])
    have = {
        "generation": len(generations(slots, today)) == 1,
        "treatment": _treatment_known(slots),
        "visit": slots.get("visit") in VISITS or not _visit_matters(slots, by_visit),
        # 치료를 모르면 급여인지부터 묻지 않는다 (도수치료처럼 이름만으로 정해질 수 있다)
        "pay": _pay_known(slots, pay_of) or not any(i["name"] for i in items),
        "severe": not _ask_severe(slots, today, pay_of, by_severe),
        "days": bool(slots.get("days")) or not any(i["name"] and per_day(i["name"]) for i in items),
        "amount": bool(items) and all(i["amount"] is not None for i in items),
    }
    return [n for n in needs if not have[n]]


def ask_text(lack: list[str], slots: dict, today: date) -> str:
    """빠진 것만 한 번에 묻는 문장."""
    lines = []
    for n in lack:
        if n == "generation":
            lines.append(_ask_generation(slots, today))
        elif n == "treatment":
            lines.append("어떤 치료나 검사를 받으셨나요?")
        elif n == "visit":
            lines.append("입원, 통원, 약 처방 중 무엇인가요?")
        elif n == "pay":
            lines.append("진료비 영수증에서 급여(건강보험 적용) 항목인가요, 비급여 항목인가요?")
        elif n == "severe":
            lines.append("산정특례 대상 질환(암 · 뇌혈관 · 심장 · 희귀 · 중증난치질환 등)으로 받은 치료인가요? "
                         "5세대는 여기에 따라 비급여 보장이 달라져요. 잘 모르면 모른다고 하셔도 돼요.")
        elif n == "days":
            lines.append("모두 며칠 입원하셨나요? 병실료는 하루 평균으로 한도를 계산해요.")
        elif n == "amount":
            names = [i["name"] for i in slots.get("items", []) if i["amount"] is None and i["name"]]
            lines.append(f"한 번에 낸 금액은 얼마인가요? ({' · '.join(names)} 각각)" if len(names) > 1
                         else "병원에 낸 금액은 얼마인가요? 여러 번 받았으면 한 번에 낸 금액과 횟수를 알려 주세요.")
    return "정확히 안내해 드리려면 아래 내용이 필요해요.\n" + "\n".join(f"- {line}" for line in lines)


def _ask_generation(slots: dict, today: date) -> str:
    found = generations(slots, today)
    if slots.get("switched"):
        if not found or not slots.get("switch_month"):
            return "지금의 실손보험으로 바꾼 때는 몇 년 몇 월인가요?"
        if _gens(_span(slots["switch_year"], slots["switch_month"], None), today) == {4}:
            return "바꾼 지 5년이 지나 5세대로 재가입됐을 수 있어요. 5세대로 바뀌었나요, 아직 4세대인가요?"
        return "2026년 5월 6일부터는 5세대예요. 지금 실손은 그 전에 바꾼 4세대인가요, 그날이나 뒤에 바꾼 5세대인가요?"
    if found and not slots.get("join_month"):
        return f"{slots['join_year']}년 몇 월에 가입하셨나요? 가입한 뒤 다른 실손으로 전환하거나 재가입한 적이 있으면 그것도 알려 주세요."
    if found and _gens(_span(slots["join_year"], slots["join_month"], slots.get("join_day")), today) == {4}:
        return "가입한 지 5년이 지나 5세대로 재가입됐을 수 있어요. 5세대로 바뀌었나요, 아직 4세대인가요?"
    if found:
        return f"{slots['join_year']}년 {slots['join_month']}월 며칠에 가입하셨나요?"
    return "실손보험에 언제 가입하셨나요? (몇 년 몇 월) 그 뒤 다른 실손으로 전환하거나 재가입했다면 그 시기도 알려 주세요."


UNSUPPORTED = ("{gens}세대 실손보험은 아직 다루지 않아 답변드리기 어렵습니다. 지금은 4세대(2021년 7월부터)와 "
               "5세대(2026년 5월 6일부터)만 안내하고 있어요. 가입한 보험사에 확인해 주세요.")


def cases(slots: dict, today: date, pay_of=_no, by_visit=_yes) -> list[dict]:
    """답할 경우 목록. 정보가 다 있으면 1개, 모르는 것이 남으면 세대 · 급여/비급여 · 입원/통원으로 나눈다 (최대 MAX_CASES개)."""
    needs = {n for k in slots["kinds"] for n in NEEDS.get(k, ())}
    if "generation" not in needs:
        found = [g for g in generations(slots, today) if g in SUPPORTED]
        return [{"generation": found[0] if len(found) == 1 else None, "visit": slots.get("visit"), "pay": slots.get("pay")}]
    gens = [g for g in generations(slots, today) if g in SUPPORTED] or list(SUPPORTED)
    visits = [slots.get("visit")]
    if "visit" in needs and slots.get("visit") not in VISITS and _visit_matters(slots, by_visit):
        visits = ["입원", "통원"]
    pays = [slots.get("pay")]
    if "pay" in needs and any(i["name"] for i in slots.get("items", [])) and not _pay_known(slots, pay_of):
        pays = list(PAYS)
    if len(gens) * len(visits) * len(pays) > MAX_CASES:  # 너무 많으면 입원/통원은 나누지 않는다 (세대를 빠뜨리지 않게)
        visits = [None]
    return [{"generation": g, "visit": v, "pay": p} for g in gens for p in pays for v in visits][:MAX_CASES]


def _notice(found: list[int], needs_gen: bool) -> str:
    """답에 붙일 알림: 다루지 않는 세대일 수도 있을 때."""
    out = [g for g in found if g not in SUPPORTED]
    if out:
        return f"이 답은 4 · 5세대 약관 기준이에요. {' · '.join(map(str, out))}세대라면 다를 수 있으니 가입한 보험사에 확인해 주세요."
    if needs_gen and not found:
        return "가입 시기를 몰라 4 · 5세대 기준으로 답했어요. 2021년 6월까지 가입했고 그 뒤 바꾸지 않았다면 다를 수 있어요."
    return ""


def decide(slots: dict, asked: int, today: date, pay_of=_no, by_severe=_no, per_day=_no, by_visit=_yes) -> dict:
    """다음에 할 일: out(안내만) · unsupported(다루지 않는 세대) · ask(되묻기) · go(답하기)."""
    inside, outside = split_kinds(slots["kinds"])
    if not inside:
        return {"step": "out", "text": out_text(outside)}
    found = generations(slots, today)
    lack = missing(slots, today, pay_of, by_severe, per_day, by_visit)
    needs_gen = any("generation" in NEEDS.get(k, ()) for k in inside)
    if any(k in GEN_ONLY for k in inside) and found and not set(found) & set(SUPPORTED):
        return {"step": "unsupported", "text": UNSUPPORTED.format(gens=" · ".join(map(str, found)))}
    can_ask = [n for n in lack if n not in slots.get("unknown", [])]
    if can_ask and asked < MAX_ASK and not slots.get("no_more"):
        return {"step": "ask", "text": ask_text(can_ask, slots, today), "missing": can_ask}
    plan = {"step": "go", "cases": cases(slots, today, pay_of, by_visit), "missing": lack}
    if notice := _notice(found, needs_gen):
        plan["notice"] = notice
    return plan
