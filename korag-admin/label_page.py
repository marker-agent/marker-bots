"""라벨 시트(CSV)를 브라우저에서 보기 편한 웹페이지(HTML 한 파일)로 만든다.

- 라벨_A.csv → 라벨_A.html, 라벨_B.csv → 라벨_B.html (label_sheet.py를 먼저 실행)
- 받는 사람은 HTML을 더블클릭해서 열고, 버튼으로 정답/부분/오답을 고르고 메모를 적는다.
- 적은 내용은 그 브라우저에 자동 저장된다 (창을 닫았다 열어도 남음, 같은 PC · 같은 브라우저일 때).
- 다 하면 "CSV로 저장"을 누르면 라벨_A_결과.csv가 내려받아진다 → 그 파일을 보내면 끝.
- 인터넷 없이 열린다 (외부 라이브러리 안 씀).

실행: python label_page.py
"""

import csv
import hashlib
import json

import lab

OUT = lab.RESULTS / "labels"

PAGE = r"""<!doctype html>
<html lang="ko">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>라벨 붙이기 __NAME__</title>
<style>
:root{--bg:#f6f7f9;--card:#fff;--ink:#1d232b;--sub:#5d6875;--line:#e2e6eb;--accent:#2f6fde;
--ok:#1f9d55;--ok-bg:#e6f6ec;--part:#c27c0e;--part-bg:#fdf3e1;--bad:#d64545;--bad-bg:#fdeaea;--gold-bg:#f1f6ff;--bot-bg:#fafafa}
@media (prefers-color-scheme:dark){:root{--bg:#14171b;--card:#1d2126;--ink:#e6e9ed;--sub:#9aa4b0;--line:#2e343b;--accent:#6b9cff;
--ok:#4cc47f;--ok-bg:#183424;--part:#e3a740;--part-bg:#3a2d14;--bad:#f07171;--bad-bg:#3d1d1d;--gold-bg:#1b2536;--bot-bg:#202429}}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--ink);font:15px/1.6 "Pretendard","Malgun Gothic",system-ui,sans-serif}
header{position:sticky;top:0;z-index:5;background:var(--card);border-bottom:1px solid var(--line);padding:12px 16px}
.top{max-width:1100px;margin:0 auto;display:flex;flex-wrap:wrap;gap:10px;align-items:center}
h1{font-size:18px;margin:0 8px 0 0}
.bar{flex:1;min-width:160px;height:10px;background:var(--line);border-radius:99px;overflow:hidden}
.bar i{display:block;height:100%;background:var(--accent);width:0;transition:width .2s}
.count{font-variant-numeric:tabular-nums;color:var(--sub);min-width:90px}
select,button{font:inherit}
.save{background:var(--accent);color:#fff;border:0;border-radius:8px;padding:8px 14px;cursor:pointer;font-weight:600}
.filter{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;padding:7px 8px}
.help{max-width:1100px;margin:14px auto 0;padding:0 16px;color:var(--sub);font-size:14px}
.help details{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:10px 14px}
.help summary{cursor:pointer;color:var(--ink);font-weight:600}
.help table{border-collapse:collapse;margin:8px 0}
.help td{border-top:1px solid var(--line);padding:4px 10px 4px 0;vertical-align:top}
main{max-width:1100px;margin:0 auto;padding:16px}
.card{background:var(--card);border:1px solid var(--line);border-radius:12px;padding:16px;margin-bottom:16px;scroll-margin-top:90px}
.card.focus{outline:2px solid var(--accent)}
.card.done{border-left:5px solid var(--sub)}
.card[data-l="정답"]{border-left-color:var(--ok)}.card[data-l="부분"]{border-left-color:var(--part)}.card[data-l="오답"]{border-left-color:var(--bad)}
.head{display:flex;gap:8px;align-items:center;margin-bottom:6px;color:var(--sub);font-size:13px}
.tag{border:1px solid var(--line);border-radius:99px;padding:0 8px}
.q{font-size:17px;font-weight:600;margin:2px 0 12px}
.cols{display:grid;grid-template-columns:1fr 1fr;gap:12px}
@media (max-width:760px){.cols{grid-template-columns:1fr}}
.box{border-radius:10px;padding:10px 12px;border:1px solid var(--line)}
.box.gold{background:var(--gold-bg)}.box.bot{background:var(--bot-bg)}
.box h3{margin:0 0 4px;font-size:13px;color:var(--sub);font-weight:600}
.txt{white-space:pre-wrap;word-break:break-word}
.src{margin-top:8px;font-size:12px;color:var(--sub);white-space:pre-wrap;word-break:break-all}
.pick{display:flex;flex-wrap:wrap;gap:8px;margin-top:12px;align-items:flex-start}
.pick button{border:1px solid var(--line);background:var(--card);color:var(--ink);border-radius:8px;padding:8px 18px;cursor:pointer;font-weight:600}
.pick button.on[data-v="정답"]{background:var(--ok-bg);border-color:var(--ok);color:var(--ok)}
.pick button.on[data-v="부분"]{background:var(--part-bg);border-color:var(--part);color:var(--part)}
.pick button.on[data-v="오답"]{background:var(--bad-bg);border-color:var(--bad);color:var(--bad)}
.pick textarea{flex:1;min-width:220px;min-height:40px;border:1px solid var(--line);border-radius:8px;padding:8px;background:var(--card);color:var(--ink);font:inherit;resize:vertical}
mark{border-radius:4px;padding:0 2px;color:inherit}
mark.same{background:var(--ok-bg);box-shadow:inset 0 -2px 0 var(--ok)}
mark.diff{background:var(--part-bg);box-shadow:inset 0 -2px 0 var(--part)}
.toggle{display:flex;align-items:center;gap:4px;color:var(--sub);font-size:14px;cursor:pointer}
body.plain mark{background:none;box-shadow:none;padding:0}
body.plain .ph, body.plain .legend{display:none}
.ph{display:inline-block;border-radius:99px;padding:0 8px;font-weight:600;font-size:12px;border:1px solid var(--line)}
.ph.yes{color:var(--ok);border-color:var(--ok)}
.ph.no{color:var(--sub)}
.legend{display:flex;gap:12px;flex-wrap:wrap;font-size:13px;color:var(--sub);margin:4px 0 0}
.empty{color:var(--sub);text-align:center;padding:40px}
.toast{position:fixed;bottom:20px;left:50%;transform:translateX(-50%);background:var(--ink);color:var(--bg);padding:8px 16px;border-radius:8px;opacity:0;transition:opacity .2s;pointer-events:none}
.toast.show{opacity:1}
</style>
</head>
<body>
<header><div class="top">
  <h1>라벨 붙이기 __NAME__</h1>
  <div class="bar"><i id="bar"></i></div>
  <span class="count" id="count"></span>
  <select class="filter" id="filter">
    <option value="all">전체</option><option value="todo">안 한 것만</option><option value="common">공통만</option>
  </select>
  <label class="toggle"><input type="checkbox" id="assist" checked> 도움 표시</label>
  <button class="save" id="save">CSV로 저장</button>
</div></header>

<div class="help">
<div class="legend"><span><mark class="same">초록</mark> 양쪽에 같은 숫자·기관명이 있음</span><span><mark class="diff">노랑</mark> 한쪽에만 있음</span><span>색과 "정답 쪽을 봤어요" 표시는 찾기 쉽게 하려는 것일 뿐, 맞다·틀리다가 아니에요 (정답 쪽을 보고도 틀리게 답할 수 있어요)</span></div>
<details>
<summary>하는 법 · 판정 기준 (처음에 한 번 읽어 주세요)</summary>
<p>질문, 정답(korag), 챗봇 답을 읽고 <b>정답 / 부분 / 오답</b>을 누르세요. 부분이나 오답이면 메모에 무엇이 틀렸는지 짧게 적어 주세요.
적은 내용은 이 브라우저에 자동 저장돼요. 다 하면 위의 <b>CSV로 저장</b>을 눌러 내려받은 파일을 보내 주세요.</p>
<table>
<tr><td><b>정답</b></td><td>정답의 핵심 내용이 다 맞음. 표현이 달라도 됨</td></tr>
<tr><td><b>부분</b></td><td>맞은 것도 있지만 핵심이 하나 이상 빠짐</td></tr>
<tr><td><b>오답</b></td><td>핵심이 틀렸거나 정답과 다른 말을 함. 숫자·날짜·기관명이 틀리면 오답. "자료에 없어요"도 오답</td></tr>
</table>
<p>정답에 없는 말을 덧붙였어도 틀린 내용이 아니면 괜찮아요. 애매하면 <b>부분</b> + 메모에 "애매: 이유".
"공통" 표시 문항은 다른 사람도 똑같이 받았어요. 상의하지 말고 각자 판정해 주세요.
"챗봇 검색 1등 문서·쪽"은 참고만 하고, 판정은 답 내용으로 해요.
색칠과 쪽 표시가 판정에 영향을 줄 것 같으면 위의 <b>도움 표시</b>를 끄고 붙여도 돼요.</p>
<p>단축키: 문항을 클릭한 뒤 <b>1</b> 정답 · <b>2</b> 부분 · <b>3</b> 오답 · <b>J/K</b> 다음/이전 문항</p>
</details></div>

<main id="list"></main>
<div class="toast" id="toast"></div>

<script id="data" type="application/json">__DATA__</script>
<script>
const NAME = "__NAME__";
const HEADER = __HEADER__;
const rows = JSON.parse(document.getElementById("data").textContent);
// 저장은 번호(L001)가 아니라 문항 내용으로 만든 uid로: 시트를 다시 만들어 번호가 바뀌어도 다른 문항에 안 붙음
const KEY = "marker-label-v2-" + NAME;
let state = {};
try { state = JSON.parse(localStorage.getItem(KEY) || "{}"); } catch (e) { state = {}; }
function persist(){ try { localStorage.setItem(KEY, JSON.stringify(state)); } catch (e) {} }

function esc(s){ return s.replace(/[&<>"]/g, c => ({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c])); }

// 숫자·날짜·기관명 칠하기 (판정은 안 함: 양쪽에 같은 글자가 있으면 초록, 한쪽에만 있으면 노랑)
const UNIT = "조원|억원|만원|천원|원|조|억|만|%|퍼센트|개소|개|명|곳|건|년도|년|월|일|시|분|층|점|배|위|차|호|쪽|회|세|km|㎡";
const DATE = /(?:(\d{4})년\s?)?(\d{1,2})월\s?(\d{1,2})일|[’']?(\d{2}|\d{4})\.\s?(\d{1,2})\.\s?(\d{1,2})\.?/g;
const TIME = /\d{1,2}:\d{2}(?:\s?~\s?\d{1,2}:\d{2})?/g;
const NUM = new RegExp("\\d+(?:[.,]\\d+)*(?:\\s?(?:" + UNIT + "))?", "g");
const ORG = /㈜[가-힣A-Za-z]+|[가-힣]{2,}(?:공사|공단|재단|위원회|연구원|진흥원|평가원|은행|센터|협회|회|청|처|부)(?![가-힣])/g;
const NOT_ORG = new Set(["일부","전부","내부","외부","본부","세부","대부","정부","부처","대처"]);
function dateKey(m){ const y = m[1] || m[4] || ""; const mo = m[2] || m[5], d = m[3] || m[6]; return "d:" + (y ? +y % 100 : "") + "-" + +mo + "-" + +d; }
function tokens(raw){
  const out = [];
  for (const m of raw.matchAll(DATE)) out.push({t:m[0], i:m.index, kind:"date", key:dateKey(m)});
  for (const m of raw.matchAll(TIME)) out.push({t:m[0], i:m.index, kind:"time", key:m[0].replace(/\s/g,"")});
  for (const m of raw.matchAll(NUM)) out.push({t:m[0], i:m.index, kind:"num"});
  for (const m of raw.matchAll(ORG)) if (!NOT_ORG.has(m[0])) out.push({t:m[0], i:m.index, kind:"org"});
  return out;
}
function numKey(t){ const s = t.replace(/\s/g,"").replace(/,/g,""); const v = (s.match(/^[\d.]+/)||[""])[0].replace(/\.$/,""); return {full:s, val:v, unit:s.slice(v.length)}; }
function keysOf(raw){
  const k = {raw, nums:[], keys:new Set()};
  for (const x of tokens(raw)) {
    if (x.kind === "num") k.nums.push(numKey(x.t));
    if (x.key) { k.keys.add(x.key); if (x.kind === "date") k.keys.add(x.key.replace(/^d:\d*-/, "d:-")); }
  }
  return k;
}
function same(x, other){
  if (x.kind === "org") return other.raw.includes(x.t);
  if (x.kind === "date") return other.keys.has(x.key) || other.keys.has(x.key.replace(/^d:\d*-/, "d:-"));
  if (x.kind === "time") return other.keys.has(x.key);
  const a = numKey(x.t);
  return other.nums.some(b => b.full === a.full || (b.val === a.val && (!a.unit || !b.unit)));
}
function md(raw, otherRaw){
  let toks = [];
  if (otherRaw !== undefined){
    const other = keysOf(otherRaw);
    toks = tokens(raw).sort((a,b) => a.i - b.i || b.t.length - a.t.length);
    const kept = []; let end = -1;
    for (const x of toks) if (x.i >= end && x.t.trim() && /[\d가-힣]/.test(x.t)) { kept.push({...x, hit: same(x, other)}); end = x.i + x.t.length; }
    toks = kept;
  }
  let html = "", pos = 0;
  for (const x of toks){
    html += esc(raw.slice(pos, x.i)) + `<mark class="${x.hit ? "same" : "diff"}">${esc(x.t)}</mark>`;
    pos = x.i + x.t.length;
  }
  html += esc(raw.slice(pos));
  return html.replace(/\*\*(.+?)\*\*/g, "<b>$1</b>");
}

const list = document.getElementById("list");
let focusIdx = -1;  // 아직 아무 문항도 안 고름 → 1/2/3 단축키 무시

function render(){
  const f = document.getElementById("filter").value;
  list.innerHTML = "";
  focusIdx = -1;
  const shown = rows.filter(r => f === "all" || (f === "todo" && !(state[r.uid]||{}).label) || (f === "common" && r.common));
  if (!shown.length) list.innerHTML = '<div class="empty">보여줄 문항이 없어요.</div>';
  for (const r of shown){
    const s = state[r.uid] || {};
    const el = document.createElement("section");
    el.className = "card" + (s.label ? " done" : "");
    if (s.label) el.dataset.l = s.label;
    el.id = r.no; el.tabIndex = 0;
    el.innerHTML = `
      <div class="head"><b>${r.no}</b>${r.common ? '<span class="tag">공통</span>' : ""}</div>
      <div class="q">${esc(r.q)}</div>
      <div class="cols">
        <div class="box gold"><h3>정답 (korag)</h3><div class="txt">${md(r.gold, r.answer)}</div><div class="src">${esc(r.goldsrc)}</div></div>
        <div class="box bot"><h3>챗봇 답</h3><div class="txt">${md(r.answer, r.gold)}</div><div class="src"><span class="ph ${r.pagehit ? "yes" : "no"}">${r.pagehit ? "✓ 검색 1등이 정답 쪽" : "검색 1등은 정답 쪽 아님"}</span>\n챗봇 검색 1등 문서·쪽\n${esc(r.botsrc)}</div></div>
      </div>
      <div class="pick">
        ${["정답","부분","오답"].map((v,i) => `<button data-v="${v}" class="${s.label===v?"on":""}" title="단축키 ${i+1}">${v}</button>`).join("")}
        <textarea placeholder="메모 (부분·오답이면 무엇이 틀렸나)">${esc(s.memo||"")}</textarea>
      </div>`;
    el.querySelectorAll(".pick button").forEach(b => b.onclick = () => setLabel(r, b.dataset.v));
    el.querySelector("textarea").oninput = e => { (state[r.uid] ||= {}).memo = e.target.value; persist(); };
    el.addEventListener("focusin", () => markFocus(r.no));
    el.addEventListener("click", () => markFocus(r.no));
    list.appendChild(el);
  }
  progress();
}

function setLabel(r, v){
  const s = (state[r.uid] ||= {});
  s.label = s.label === v ? "" : v;
  persist();
  const el = document.getElementById(r.no);
  el.classList.toggle("done", !!s.label);
  if (s.label) el.dataset.l = s.label; else delete el.dataset.l;
  el.querySelectorAll(".pick button").forEach(b => b.classList.toggle("on", b.dataset.v === s.label));
  progress();
}

function markFocus(no){
  document.querySelectorAll(".card.focus").forEach(c => c.classList.remove("focus"));
  const el = document.getElementById(no); if (el) el.classList.add("focus");
  focusIdx = [...list.children].indexOf(el);
}

function progress(){
  const done = rows.filter(r => (state[r.uid]||{}).label).length;
  document.getElementById("count").textContent = `${done} / ${rows.length} 완료`;
  document.getElementById("bar").style.width = (done / rows.length * 100) + "%";
}

document.addEventListener("keydown", e => {
  if (e.target.tagName === "TEXTAREA" || e.target.tagName === "SELECT") return;
  const cards = [...list.querySelectorAll(".card")];
  const cur = focusIdx >= 0 ? cards[focusIdx] : null;
  if (["1","2","3"].includes(e.key) && cur){ setLabel(rows.find(r => r.no === cur.id), ["정답","부분","오답"][+e.key-1]); }
  if ((e.key === "j" || e.key === "k") && cards.length){
    focusIdx = Math.max(0, Math.min(cards.length-1, focusIdx + (e.key === "j" ? 1 : -1)));
    cards[focusIdx].scrollIntoView({behavior:"smooth", block:"start"});
    markFocus(cards[focusIdx].id);
  }
});

document.getElementById("filter").onchange = render;

// 도움 표시(색칠 · 쪽 표시) 켜고 끄기. 고른 값은 이 브라우저에 기억
const assist = document.getElementById("assist");
try { assist.checked = localStorage.getItem(KEY + "-assist") !== "off"; } catch (e) {}
function applyAssist(){ document.body.classList.toggle("plain", !assist.checked); try { localStorage.setItem(KEY + "-assist", assist.checked ? "on" : "off"); } catch (e) {} }
assist.onchange = applyAssist;
applyAssist();

function csvCell(v){ v = String(v ?? ""); return /[",\n\r]/.test(v) ? '"' + v.replace(/"/g,'""') + '"' : v; }
document.getElementById("save").onclick = () => {
  const todo = rows.filter(r => !(state[r.uid]||{}).label).length;
  if (todo && !confirm(`아직 ${todo}개를 안 했어요. 그래도 지금까지 한 것을 저장할까요?`)) return;
  const lines = [HEADER.map(csvCell).join(",")];
  for (const r of rows){
    const s = state[r.uid] || {};
    lines.push([r.no, r.common ? "공통" : "", r.q, r.gold, r.goldsrc, r.answer, r.botsrc, s.label||"", s.memo||""].map(csvCell).join(","));
  }
  const blob = new Blob(["﻿" + lines.join("\r\n")], {type:"text/csv;charset=utf-8"});
  const a = document.createElement("a");
  a.href = URL.createObjectURL(blob); a.download = `라벨_${NAME}_결과.csv`;
  document.body.appendChild(a); a.click(); a.remove();
  const t = document.getElementById("toast"); t.textContent = `라벨_${NAME}_결과.csv 저장했어요. 이 파일을 보내 주세요.`;
  t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 3000);
};

render();
</script>
</body>
</html>
"""

def page_hit(goldsrc: str, botsrc: str) -> bool:
    """챗봇 검색 1등 (파일, 쪽)이 정답 (파일, 쪽) 중 하나인가. 칸 모양: '파일.pdf p3, 4' / '파일.pdf p7\\n파일.pdf p9'"""
    name, pages = goldsrc.rsplit(" p", 1)
    gold = {(name.strip(), p.strip()) for p in pages.split(",")}
    seen = set()
    for line in botsrc.splitlines():
        if " p" in line:
            n, p = line.rsplit(" p", 1)
            seen.add((n.strip(), p.strip()))
    return bool(gold & seen)


for name in ("A", "B"):
    with open(OUT / f"라벨_{name}.csv", encoding="utf-8-sig", newline="") as fp:
        reader = csv.reader(fp)
        header = next(reader)
        rows = [
            {"no": r[0], "common": r[1] == "공통", "q": r[2], "gold": r[3], "goldsrc": r[4], "answer": r[5], "botsrc": r[6],
             "pagehit": page_hit(r[4], r[6]),
             # 브라우저 저장 키: 번호가 아니라 내용으로 (시트를 다시 만들어도 같은 문항에만 붙음)
             "uid": hashlib.sha1("\x1f".join(r[2:7]).encode("utf-8")).hexdigest()[:16]}
            for r in reader
        ]
    data = json.dumps(rows, ensure_ascii=False).replace("</", "<\\/")
    html = (PAGE.replace("__NAME__", name).replace("__HEADER__", json.dumps(header, ensure_ascii=False))
            .replace("__DATA__", data))
    (OUT / f"라벨_{name}.html").write_text(html, encoding="utf-8")
    print(f"라벨_{name}.html  ({len(rows)}문항)")
print(f"저장: {OUT}")
