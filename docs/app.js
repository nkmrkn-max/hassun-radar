/* はっすんレーダー 画面側のプログラム（ビルド不要・素のJavaScript） */
"use strict";

const LS = {
  get(key, def) {
    try { const v = localStorage.getItem("hr." + key); return v === null ? def : JSON.parse(v); } catch { return def; }
  },
  set(key, val) { localStorage.setItem("hr." + key, JSON.stringify(val)); },
};

const KIND_LABEL = { apply: "受付", order: "注文受付", sale: "発売", result: "当落発表", payment: "入金", other: "日時" };
const WEEK = ["日", "月", "火", "水", "木", "金", "土"];
const state = {
  items: [], meta: null, errors: [],
  tab: "new", filter: LS.get("filter", "all"), schedFilter: LS.get("schedFilter", "all"), q: "",
  applyStatus: LS.get("applyStatus", {}), manual: LS.get("manual", []),
  prevVisit: LS.get("lastVisit", null),
};

const $ = (s, el = document) => el.querySelector(s);
const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

// ------------------------------------------------------------ 日付ユーティリティ（常に日本時間で表示）
const toDate = (s) => (s ? new Date(s) : null);
const pad = (n) => String(n).padStart(2, "0");
const JST_OFFSET = 9 * 3600 * 1000;
function jst(d) {
  const x = new Date(d.getTime() + JST_OFFSET);
  return { y: x.getUTCFullYear(), mo: x.getUTCMonth() + 1, d: x.getUTCDate(), w: x.getUTCDay(), h: x.getUTCHours(), mi: x.getUTCMinutes() };
}
function fmtDate(d, withTime = true) {
  if (!d) return "";
  const j = jst(d);
  const base = `${j.mo}/${j.d}(${WEEK[j.w]})`;
  return withTime ? `${base} ${pad(j.h)}:${pad(j.mi)}` : base;
}
function fmtLeft(ms) {
  const m = Math.floor(ms / 60000);
  if (m < 60) return `あと${m}分`;
  const h = Math.floor(m / 60);
  if (h < 48) return `あと${h}時間`;
  return `あと${Math.floor(h / 24)}日`;
}
const dayKey = (d) => { const j = jst(d); return `${j.y}-${pad(j.mo)}-${pad(j.d)}`; };
// 日本時間の今日0時
function todayStartJST() {
  const j = jst(new Date());
  return new Date(Date.UTC(j.y, j.mo - 1, j.d) - JST_OFFSET);
}
const hasTime = (s) => s && !/T00:00:00/.test(s);

// ------------------------------------------------------------ データ読み込み
async function loadJSON(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

async function load() {
  $("#updated").textContent = "読み込み中…";
  try {
    const [items, meta, errors] = await Promise.all([
      loadJSON("data/items.json"), loadJSON("data/meta.json"), loadJSON("data/errors.json").catch(() => ({ errors: [] })),
    ]);
    state.items = items.items;
    state.meta = meta;
    state.errors = errors.errors || [];
    const g = toDate(meta.generated_at);
    const okCount = meta.sources.filter((s) => s.ok).length;
    $("#updated").textContent = `最終更新 ${fmtDate(g)}　情報源 ${okCount}/${meta.sources.length} 正常　${state.items.length}件`;
  } catch (e) {
    $("#updated").textContent = "データを読み込めませんでした（通信状況を確認してください）";
    console.error(e);
  }
  render();
  // 今回の訪問時刻を記録（次回「NEW」判定に使う）
  LS.set("lastVisit", new Date().toISOString());
}

function allItems() {
  const manual = state.manual.map((m) => ({ ...m, reliability: "unverified", source_name: "手動追加", relevance: "self", importance: 4 }));
  return [...manual, ...state.items];
}

function isNew(it) {
  const fs = toDate(it.first_seen);
  if (!fs) return false;
  if (state.prevVisit) return fs > new Date(state.prevVisit);
  return Date.now() - fs.getTime() < 24 * 3600 * 1000;
}

// ------------------------------------------------------------ カード描画
function card(it, opts = {}) {
  const li = $("#tpl-card").content.firstElementChild.cloneNode(true);
  const cats = state.meta?.categories || {};
  const relLabel = state.meta?.reliability_labels || { official: "公式", press: "報道", unverified: "未確認" };
  const meta = li.querySelector(".card__meta");
  if (opts.showNew !== false && isNew(it)) meta.append(el("span", "badge badge--new", "NEW"));
  meta.append(el("span", `badge badge--${it.reliability}`, relLabel[it.reliability] || it.reliability));
  meta.append(el("span", "badge badge--cat", cats[it.category] || it.category));
  if (it.relevance === "self") meta.append(el("span", "badge badge--self", "本人"));
  const stars = el("span", "stars", "★".repeat(it.importance || 1));
  stars.title = `重要度 ${it.importance}/5`;
  meta.append(stars);
  if ((it.importance || 0) >= 4) li.classList.add("is-high");

  const a = li.querySelector(".card__title");
  a.textContent = it.title;
  if (/^https?:\/\//.test(it.url || "")) a.href = it.url; else a.removeAttribute("href");

  const when = [];
  const s = toDate(it.event_start), e = toDate(it.event_end);
  if (s) {
    let t = fmtDate(s, hasTime(it.event_start) && !it.all_day);
    if (e && dayKey(e) !== dayKey(s)) t += ` 〜 ${fmtDate(e, false)}`;
    when.push(`📅 ${t}`);
  } else if (it.published) {
    when.push(`掲載 ${fmtDate(toDate(it.published), false)}`);
  }
  if (it.memo) when.push(it.memo);
  li.querySelector(".card__when").textContent = when.join("　");

  const ul = li.querySelector(".card__deadlines");
  const now = Date.now();
  for (const d of (it.deadlines || []).slice(0, opts.allDeadlines ? 10 : 3)) {
    const row = el("li", "dl");
    const ds = toDate(d.start), de = toDate(d.end);
    row.append(el("span", "dl__kind", KIND_LABEL[d.kind] || "日時"));
    let range = "";
    if (ds && de) range = `${fmtDate(ds)} 〜 ${fmtDate(de)}`;
    else if (de) range = `〜 ${fmtDate(de)} まで`;
    else if (ds) range = `${fmtDate(ds)} から`;
    row.append(el("span", "", range));
    if (de && de.getTime() < now) row.classList.add("is-past");
    else if (ds && ds.getTime() > now) row.append(el("span", "dl__left", `開始${fmtLeft(ds - now)}`));
    else if (de) row.append(el("span", "dl__left", `締切${fmtLeft(de - now)}`));
    else if (ds && ds.getTime() < now) row.classList.add("is-past");
    row.title = d.label || "";
    ul.append(row);
  }

  li.querySelector(".card__summary").textContent = it.summary || "";

  const foot = li.querySelector(".card__foot");
  foot.append(el("span", "", it.source_name || ""));
  if (it.first_seen) foot.append(el("span", "", `取得 ${fmtDate(toDate(it.first_seen))}`));
  if (it.related_url && /^https?:\/\//.test(it.related_url)) {
    const r = el("a", "", "関連公式ページ");
    r.href = it.related_url; r.target = "_blank"; r.rel = "noopener noreferrer";
    foot.append(r);
  }
  if (it.also && it.also.length) foot.append(el("span", "", `ほか${it.also.length}媒体`));
  if (opts.applyToggle || (it.deadlines && it.deadlines.length) || ["ticket", "apply", "campaign"].includes(it.category)) {
    foot.append(applyToggle(it, li));
  }
  if (it.manual) {
    const del = el("button", "btn btn--ghost btn--small", "削除");
    del.onclick = () => { state.manual = state.manual.filter((m) => m.id !== it.id); LS.set("manual", state.manual); render(); };
    foot.append(del);
  }
  if (state.applyStatus[it.id]) li.classList.add("is-done");
  return li;
}

function applyToggle(it, li) {
  const box = el("div", "apply");
  const opts = [["", "未"], ["applied", "申込済"], ["skip", "見送り"]];
  for (const [val, label] of opts) {
    const b = el("button", (state.applyStatus[it.id] || "") === val ? "is-on" : "", label);
    b.type = "button";
    b.onclick = () => {
      if (val) state.applyStatus[it.id] = val; else delete state.applyStatus[it.id];
      LS.set("applyStatus", state.applyStatus);
      box.querySelectorAll("button").forEach((x) => x.classList.remove("is-on"));
      b.classList.add("is-on");
      li.classList.toggle("is-done", !!val);
      updateBadge();
    };
    box.append(b);
  }
  return box;
}

// ------------------------------------------------------------ 新着
const NEW_FILTERS = [
  ["all", "すべて", () => true],
  ["important", "★重要", (it) => it.importance >= 4],
  ["self", "本人", (it) => it.relevance === "self"],
  ["apply", "チケット・応募", (it) => ["ticket", "apply", "campaign"].includes(it.category)],
  ["official", "公式のみ", (it) => it.reliability === "official"],
  ["tvradio", "TV・ラジオ", (it) => ["tv", "radio"].includes(it.category)],
  ["magazine", "雑誌", (it) => it.category === "magazine"],
  ["movie", "映画・舞台", (it) => ["movie", "stage"].includes(it.category)],
  ["youtube", "YouTube・配信", (it) => ["youtube", "stream"].includes(it.category)],
  ["press", "報道", (it) => it.reliability === "press"],
];

function renderChips(container, filters, current, onPick) {
  container.replaceChildren();
  for (const [key, label] of filters) {
    const c = el("button", "chip" + (key === current ? " is-on" : ""), label);
    c.type = "button";
    c.onclick = () => onPick(key);
    container.append(c);
  }
}

function renderNew() {
  renderChips($("#chips"), NEW_FILTERS, state.filter, (k) => { state.filter = k; LS.set("filter", k); renderNew(); });
  const f = (NEW_FILTERS.find((x) => x[0] === state.filter) || NEW_FILTERS[0])[2];
  const q = state.q.trim().toLowerCase();
  const list = allItems()
    .filter(f)
    .filter((it) => !q || (it.title + " " + (it.summary || "") + " " + (it.source_name || "")).toLowerCase().includes(q))
    .sort((a, b) =>
      (b.first_seen || "").slice(0, 13).localeCompare((a.first_seen || "").slice(0, 13)) ||
      (b.importance || 0) - (a.importance || 0) ||
      (b.published || b.event_start || "").localeCompare(a.published || a.event_start || ""));
  const ul = $("#list-new");
  ul.replaceChildren(...list.slice(0, 200).map((it) => card(it)));
  if (!list.length) ul.append(el("li", "empty", "該当する情報はありません"));
}

// ------------------------------------------------------------ 予定（スケジュール）
const SCHED_FILTERS = [
  ["all", "すべて", () => true],
  ["self", "本人", (it) => it.relevance === "self"],
  ["tv", "テレビ", (it) => it.category === "tv"],
  ["radio", "ラジオ", (it) => it.category === "radio"],
  ["magazine", "雑誌", (it) => it.category === "magazine"],
  ["live", "ライブ・舞台・映画", (it) => ["live", "stage", "movie", "event"].includes(it.category)],
  ["ticket", "チケット", (it) => it.category === "ticket"],
];

function renderSchedule() {
  renderChips($("#chips-schedule"), SCHED_FILTERS, state.schedFilter, (k) => { state.schedFilter = k; LS.set("schedFilter", k); renderSchedule(); });
  const f = (SCHED_FILTERS.find((x) => x[0] === state.schedFilter) || SCHED_FILTERS[0])[2];
  const today = todayStartJST();
  const seen = new Set();
  const list = allItems()
    .filter((it) => it.event_start)
    .filter((it) => {
      const end = toDate(it.event_end) || toDate(it.event_start);
      return end >= today;
    })
    .filter(f)
    .filter((it) => { // 同じ番組・同じ日時の重複を除く
      const k = it.title + it.event_start; if (seen.has(k)) return false; seen.add(k); return true;
    })
    .sort((a, b) => {
      const da = Math.max(toDate(a.event_start), today), db = Math.max(toDate(b.event_start), today);
      return da - db || (a.event_start || "").localeCompare(b.event_start || "");
    });
  const root = $("#list-schedule");
  root.replaceChildren();
  let cur = null, ul = null;
  for (const it of list) {
    const s = toDate(it.event_start);
    const shown = s < today ? today : s; // 開催中のものは今日に表示
    const k = dayKey(shown);
    if (k !== cur) {
      cur = k;
      const h = el("h3", "day" + (k === dayKey(new Date()) ? " is-today" : ""), fmtDate(shown, false));
      ul = el("ul", "list");
      root.append(h, ul);
    }
    ul.append(card(it, { showNew: false }));
  }
  if (!list.length) root.append(el("p", "empty", "今後の予定はまだありません"));
}

// ------------------------------------------------------------ 締切
function nextMoment(it) {
  const now = Date.now();
  let best = null;
  for (const d of it.deadlines || []) {
    for (const t of [d.start, d.end]) {
      const x = toDate(t);
      if (x && x.getTime() > now && (!best || x < best)) best = x;
    }
  }
  return best;
}

function deadlineItems() {
  const seen = new Set();
  return allItems()
    .filter((it) => nextMoment(it))
    .filter((it) => { // 同じ公演の締切が複数の告知に載っている場合は1つにまとめる
      const k = (it.deadlines || []).map((d) => d.kind + d.start + d.end).join("|");
      if (seen.has(k)) return false; seen.add(k); return true;
    })
    .sort((a, b) => nextMoment(a) - nextMoment(b));
}

function renderDeadline() {
  const hide = $("#hide-done").checked;
  const list = deadlineItems().filter((it) => !(hide && state.applyStatus[it.id]));
  const ul = $("#list-deadline");
  ul.replaceChildren(...list.map((it) => card(it, { allDeadlines: true, applyToggle: true })));
  if (!list.length) ul.append(el("li", "empty", "これから受付・発売の情報はありません"));
}

function updateBadge() {
  const soon = deadlineItems().filter((it) => !state.applyStatus[it.id] && nextMoment(it) - Date.now() < 3 * 86400000).length;
  const b = $("#badge-deadline");
  b.hidden = !soon;
  b.textContent = soon;
}

// ------------------------------------------------------------ 状態
function renderStatus() {
  const m = state.meta;
  const src = $("#sources"); src.replaceChildren();
  for (const s of m?.sources || []) {
    const li = el("li");
    li.append(el("span", s.ok ? "ok" : "ng", s.ok ? "● 正常 " : "● エラー "), `${s.name}（${s.count ?? 0}件）`);
    if (s.error) li.append(el("div", "note", s.error));
    src.append(li);
  }
  const un = $("#unavailable"); un.replaceChildren();
  for (const u of m?.unavailable_sources || []) {
    const li = el("li");
    li.append(el("strong", "", u.name), el("div", "note", `理由：${u.reason}`), el("div", "note", `代わりに：${u.alternative}`));
    un.append(li);
  }
  const er = $("#errors"); er.replaceChildren();
  const recent = state.errors.slice(-20).reverse();
  for (const e of recent) {
    er.append(el("li", "", `${fmtDate(toDate(e.at))} [${e.source}] ${e.message}`));
  }
  if (!recent.length) er.append(el("li", "", "エラーはありません"));
}

// ------------------------------------------------------------ 画面切り替え
function render() {
  renderNew();
  renderSchedule();
  renderDeadline();
  renderStatus();
  updateBadge();
}

function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("is-active", b.dataset.tab === tab));
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.dataset.view !== tab));
  window.scrollTo(0, 0);
}

function setupAddDialog() {
  const dlg = $("#add-dialog"), form = $("#add-form");
  const sel = form.elements.category;
  const cats = { apply: "応募・観覧募集", ticket: "チケット", campaign: "キャンペーン・CM", stream: "配信", tv: "テレビ", event: "イベント", other: "その他" };
  for (const [k, v] of Object.entries(cats)) { const o = el("option", "", v); o.value = k; sel.append(o); }
  $("#open-add").onclick = () => { form.reset(); dlg.showModal(); };
  dlg.addEventListener("close", () => {
    if (dlg.returnValue !== "ok") return;
    const f = form.elements;
    const iso = (v) => (v ? new Date(v).toISOString() : null);
    const deadlines = (f.start.value || f.end.value) ? [{ kind: f.category.value === "ticket" ? "sale" : "apply", label: "手動入力", start: iso(f.start.value), end: iso(f.end.value) }] : [];
    state.manual.unshift({
      id: "manual-" + Date.now(), manual: true, title: f.title.value, url: f.url.value, category: f.category.value,
      memo: f.memo.value, deadlines, first_seen: new Date().toISOString(),
    });
    LS.set("manual", state.manual);
    render();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
  $("#reload").onclick = load;
  $("#q").addEventListener("input", (e) => { state.q = e.target.value; renderNew(); });
  $("#hide-done").checked = LS.get("hideDone", false);
  $("#hide-done").onchange = (e) => { LS.set("hideDone", e.target.checked); renderDeadline(); };
  setupAddDialog();
  load();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
});
