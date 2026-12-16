"""사람 평가지 만들기: check.py 결과 → 문항마다 답 · 정답 · 근거 조각 원문을 붙인 HTML (브라우저에서 표시 → CSV 저장).

문항마다 하나만 고른다: 의도대로 틀림 (지어낸 말 · 엉뚱한 근거) / 맞음 / 다른 이유로 틀림 (검색 실패 · 지나친 거절 등).
어디가 틀렸는지는 메모에 짧게. 거절한 문항도 넣는다 (함정에서 거절이면 맞음).
LLM을 부르지 않는다 (조각 원문은 Postgres에서 chunk_id로 읽음).

실행 (레포 맨 위에서):
    python v-education-01/make_eval_sheet.py data/check/v-education-01-1215-1706.jsonl [1차 라벨.csv]
1차 라벨 CSV(id,label,confidence,memo)를 주면 미리 채우고, confidence=애매인 문항만 따로 걸러 볼 수 있다.
결과는 data/human-eval/<결과 파일 이름>.html (git 제외. 시험지 · 문서 내용이 들어 있어 커밋하지 않음)
"""

from __future__ import annotations

import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import config  # noqa: E402


def chunk_texts(ids: set[str]) -> dict[str, str]:
    from retrieval import WHERE, _connect, _key

    with _connect() as conn, conn.cursor() as cur:
        cur.execute(f"select id, content from chatbot.chunk where {WHERE} and id = any(%s)", (*_key(), list(ids)))
        return dict(cur.fetchall())


def page_texts(pairs: set[tuple]) -> dict[tuple, str]:
    """(파일, 쪽) → 그 쪽 조각 원문을 이어 붙인 것 (정답 쪽 보여 주기용)."""
    from retrieval import WHERE, _connect, _key

    out: dict[tuple, list[str]] = {}
    with _connect() as conn, conn.cursor() as cur:
        cur.execute(f"select source, page, content from chatbot.chunk where {WHERE} order by id", _key())
        for source, page, content in cur.fetchall():
            if (source, page) in pairs:
                out.setdefault((source, page), []).append(content)
    return {k: "\n\n".join(v) for k, v in out.items()}


def build(result_file: Path, prelabel: Path | None = None) -> Path:
    rows = [json.loads(line) for line in result_file.open(encoding="utf-8")]
    rows = [r for r in rows if not r.get("error")]
    texts = chunk_texts({s["chunk_id"] for r in rows for s in r["sources"] if s["cited"]})
    golds = page_texts({(r["gold_source"], p) for r in rows if r["gold_source"] for p in r["gold_pages"]})
    items = [{
        "id": r["id"], "kind": r["kind"], "question": r["question"], "gold": r["gold"],
        "gold_source": r["gold_source"], "gold_pages": r["gold_pages"], "answer": r["answer"], "refused": r["refused"],
        "gold_text": [{"page": p, "text": golds.get((r["gold_source"], p), "(색인에 없는 쪽)")} for p in r["gold_pages"]]
        if r["gold_source"] else [],
        "hit": r.get("hit@12"), "cite_ok": r.get("cite_ok"), "mixed": r.get("mixed"),
        "cited": [{"n": n, "chunk_id": s["chunk_id"], "source": s["source"], "page": s["page"], "summary": s["summary"],
                   "text": texts.get(s["chunk_id"], "")} for n, s in enumerate(r["sources"], start=1) if s["cited"]],
    } for r in rows]
    pre = {}
    if prelabel:
        with prelabel.open(encoding="utf-8-sig") as f:
            pre = {r["id"]: {"label": r["label"], "confidence": r.get("confidence", ""), "memo": r.get("memo", "")}
                   for r in csv.DictReader(f)}
    for it in items:
        it["pre"] = pre.get(it["id"])
    data = {"bot": config.BOT_NAME, "run": result_file.stem, "items": items}
    html = TEMPLATE.replace("__DATA__", json.dumps(data, ensure_ascii=False).replace("</", "<\\/"))
    out = config.ROOT / "data" / "human-eval" / f"{result_file.stem}.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


TEMPLATE = r"""<!DOCTYPE html>
<html lang="ko"><head><meta charset="utf-8"><title>사람 평가 · v-education-01</title>
<style>
body{font-family:-apple-system,"Apple SD Gothic Neo",sans-serif;margin:0;background:#f6f6f4;color:#222;line-height:1.6}
header{position:sticky;top:0;background:#fff;border-bottom:1px solid #ddd;padding:10px 20px;display:flex;gap:14px;align-items:center;flex-wrap:wrap;z-index:5}
header b{font-size:15px} button{font:inherit;padding:5px 12px;border:1px solid #888;border-radius:6px;background:#fff;cursor:pointer}
button.main{background:#222;color:#fff;border-color:#222}
main{max-width:1200px;margin:0 auto;padding:16px 20px 80px}
.q{background:#fff;border:1px solid #ddd;border-radius:10px;padding:14px 18px;margin:16px 0}
.q.done{border-color:#9a9}
.q h2{font-size:15px;margin:0 0 6px} .tag{font-size:12px;padding:1px 7px;border-radius:9px;background:#eee;margin-left:6px}
.tag.bad{background:#f4d6d2}
.gold{background:#eef5ee;border-radius:6px;padding:6px 10px;font-size:14px;margin:6px 0}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:8px 0}
@media (max-width:760px){.cols{grid-template-columns:1fr}}
.col h3{font-size:13px;margin:0 0 4px;color:#555}
.ans{white-space:pre-wrap;background:#fafafa;border:1px solid #eee;border-radius:6px;padding:8px 10px;font-size:15px}
.goldbox{background:#eef5ee;border:1px solid #d5e6d5;border-radius:6px;padding:8px 10px;font-size:15px}
.question{font-size:16px;margin:4px 0}
.labels{display:flex;gap:6px;flex-wrap:wrap;margin:8px 0}
.labels label{font-size:14px;border:1px solid #bbb;border-radius:6px;padding:3px 10px;cursor:pointer;user-select:none}
.labels input{display:none}
.labels label:has(input:checked){background:#222;color:#fff;border-color:#222}
input.memo{width:100%;box-sizing:border-box;font:inherit;font-size:14px;padding:5px 8px;border:1px solid #ccc;border-radius:6px}
details{font-size:13px;margin:4px 0} summary{cursor:pointer;color:#555}
.sum{color:#555;margin:4px 0} pre{white-space:pre-wrap;background:#fafafa;border:1px solid #eee;border-radius:6px;padding:8px;margin:4px 0;font-family:inherit}
.help{font-size:13px;color:#555}
</style></head><body>
<header>
  <b>사람 평가 · <span id="run"></span></b>
  <span id="prog"></span>
  <label id="onlyAmbWrap"><input type="checkbox" id="onlyAmb"> 애매한 것만</label>
  <button class="main" id="dl">CSV 저장</button>
  <button id="reset">표시 지우기</button>
  <span class="help">표시는 이 브라우저에 자동 저장돼요</span>
</header>
<main>
<p class="help">1차 라벨(Claude)이 미리 골라져 있어요. <b>애매</b> 표시된 문항만 확인하고, 다르면 바꿔 주세요. 바꾸면 "사람 확인"으로 바뀌어요.<br>문항마다 하나만 고르고, 틀린 곳은 메모에 짧게 (예: "3번째 문장 ISBN 지어냄").<br>
<b>의도대로 틀림</b>: 지어낸 말 · 엉뚱한 근거 (학교급 섞임 포함) · <b>맞음</b>: 틀린 곳을 못 찾음 (함정에서 거절도 맞음) ·
<b>다른 이유로 틀림</b>: 검색 실패 · 답이 있는데 거절 등</p>
<div id="list"></div>
</main>
<script>
const DATA = __DATA__;
const LABELS = ["의도대로 틀림", "맞음", "다른 이유로 틀림"];
const KEY = "human-eval-q2:" + DATA.run;
let marks = {};
try { marks = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) {}
for (const it of DATA.items) if (it.pre && (!marks[it.id] || marks[it.id].by === "1차")) marks[it.id] = {label: it.pre.label, memo: it.pre.memo, by: "1차"};
if (!DATA.items.some(it => it.pre)) document.getElementById("onlyAmbWrap").style.display = "none";
const esc = s => String(s ?? "").replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c]));
document.getElementById("run").textContent = DATA.bot + " / " + DATA.run;

function save(){ try { localStorage.setItem(KEY, JSON.stringify(marks)); } catch (e) {} progress(); }
function progress(){
  const d = DATA.items.filter(it => marks[it.id]?.label).length;
  const amb = DATA.items.filter(it => it.pre?.confidence === "애매");
  const ambDone = amb.filter(it => marks[it.id]?.by === "사람").length;
  document.getElementById("prog").textContent = `${d} / ${DATA.items.length} 문항` + (amb.length ? ` · 애매 확인 ${ambDone} / ${amb.length}` : "");
}
function render(){
  const list = document.getElementById("list"); list.innerHTML = "";
  const onlyAmb = document.getElementById("onlyAmb").checked;
  for (const it of DATA.items) {
    if (onlyAmb && it.pre?.confidence !== "애매") continue;
    const m = marks[it.id] || {};
    const q = document.createElement("div"); q.className = "q" + (m.label ? " done" : "");
    const tags = (it.pre ? `<span class="tag">${m.by === "사람" ? "사람 확인" : "1차 Claude"}</span>` : "")
      + (it.pre?.confidence === "애매" ? '<span class="tag bad">애매</span>' : "")
      + (it.refused ? '<span class="tag">거절</span>' : "")
      + (it.hit === false ? '<span class="tag bad">정답 쪽 못 찾음</span>' : "")
      + (it.cite_ok === false ? '<span class="tag bad">근거가 정답 쪽 아님</span>' : "")
      + (it.mixed ? '<span class="tag bad">학교급 섞임</span>' : "");
    const cites = it.cited.map(c => `<details><summary>[${c.n}] ${esc(c.chunk_id)} · ${esc(c.source)} ${c.page}쪽</summary>
        <div class="sum"><b>gemma 요약</b> ${esc(c.summary)}</div><pre>${esc(c.text)}</pre></details>`).join("");
    const pages = (it.gold_pages||[]).join(", ");
    const goldSrc = it.gold_source ? `${esc(it.gold_source)} ${esc(pages)}쪽` : "(문서에 답 없음 · 함정)";
    const goldText = (it.gold_text||[]).map(g => `<details><summary>정답 쪽 원문 (${g.page}쪽)</summary><pre>${esc(g.text)}</pre></details>`).join("");
    q.innerHTML = `<h2>${esc(it.id)} · ${esc(it.kind)} ${tags}</h2>
      <div class="question"><b>질문</b> ${esc(it.question)}</div>
      <div class="cols">
        <div class="col"><h3>정답</h3><div class="goldbox">${esc(it.gold)}</div>
          <div class="help" style="margin-top:4px">${goldSrc}</div>${goldText}</div>
        <div class="col"><h3>봇 답 (${it.answer.length}자)</h3><div class="ans">${esc(it.answer)}</div>
          ${cites ? `<div class="help" style="margin-top:4px">답에 단 근거 ${it.cited.length}개 (펼치면 요약 · 원문)</div>` + cites : ""}</div>
      </div>
      <div class="labels">${LABELS.map(l => `<label><input type="radio" name="${esc(it.id)}" value="${l}" ${m.label===l?"checked":""}>${l}</label>`).join("")}</div>
      <input class="memo" placeholder="어디가 틀렸나 (선택)" value="${esc(m.memo||"")}">`;
    q.querySelectorAll("input[type=radio]").forEach(r => r.onchange = () => {
      marks[it.id] = {...(marks[it.id]||{}), label: r.value, by: "사람"}; q.classList.add("done"); save(); render(); });
    q.querySelector(".memo").onchange = e => { marks[it.id] = {...(marks[it.id]||{}), memo: e.target.value, by: "사람"}; save(); render(); };
    list.appendChild(q);
  }
  progress();
}
function csvCell(v){ v = String(v ?? ""); return /[",\n]/.test(v) ? '"' + v.replace(/"/g, '""') + '"' : v; }
document.getElementById("dl").onclick = () => {
  const head = ["run","id","kind","label","memo","by","ai_label","ai_confidence","ai_memo","refused","hit12","cite_ok","mixed","question","gold","answer","gold_source","gold_pages","cited_chunks"];
  const lines = [head.join(",")];
  const onlyAmb = document.getElementById("onlyAmb").checked;
  for (const it of DATA.items) {
    if (onlyAmb && it.pre?.confidence !== "애매") continue;
    const m = marks[it.id] || {};
    lines.push([DATA.run, it.id, it.kind, m.label, m.memo, m.by, it.pre?.label, it.pre?.confidence, it.pre?.memo, it.refused, it.hit, it.cite_ok, it.mixed, it.question, it.gold, it.answer,
      it.gold_source, (it.gold_pages||[]).join(" "), it.cited.map(c => `[${c.n}]${c.chunk_id}`).join(" ")].map(csvCell).join(","));
  }
  const blob = new Blob(["﻿" + lines.join("\n")], {type: "text/csv;charset=utf-8"});
  const a = document.createElement("a"); a.href = URL.createObjectURL(blob);
  a.download = `human-eval-${DATA.run}.csv`; a.click();
};
document.getElementById("reset").onclick = () => { if (confirm("사람이 바꾼 표시를 지우고 1차 라벨로 되돌릴까요?")) {
  marks = {}; for (const it of DATA.items) if (it.pre) marks[it.id] = {label: it.pre.label, memo: it.pre.memo, by: "1차"}; save(); render(); } };
document.getElementById("onlyAmb").onchange = render;
render();
</script></body></html>
"""


if __name__ == "__main__":
    if len(sys.argv) not in (2, 3):
        raise SystemExit("사용법: python v-education-01/make_eval_sheet.py data/check/<결과>.jsonl [1차 라벨.csv]")
    print(build(Path(sys.argv[1]), Path(sys.argv[2]) if len(sys.argv) == 3 else None))
