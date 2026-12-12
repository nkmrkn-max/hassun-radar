/* 今日も、はっすん。 画面側のプログラム（ビルド不要・素のJavaScript） */
"use strict";

// ============================================================ 保存（この端末の中だけ）
const LS = {
  get(key, def) { try { const v = localStorage.getItem("hr." + key); return v === null ? def : JSON.parse(v); } catch { return def; } },
  set(key, val) { localStorage.setItem("hr." + key, JSON.stringify(val)); },
};

// ============================================================ 定数
const CAT = { // アイコン・色
  ticket: ["🎫", "#ff4d6d"], apply: ["🎁", "#ff7aa8"], campaign: ["🛍", "#c86bff"], live: ["🎤", "#ff9f1c"],
  stage: ["🎭", "#b5651d"], movie: ["🎬", "#7b61ff"], event: ["🎉", "#ff8c42"], tv: ["📺", "#3b9cff"],
  radio: ["📻", "#20b2aa"], magazine: ["📖", "#e0679b"], web: ["🌐", "#5c7cfa"], release: ["💿", "#845ef7"],
  goods: ["🧸", "#f59f00"], youtube: ["▶️", "#ff3b3b"], stream: ["🔴", "#ff3b3b"], fanclub: ["💌", "#e64980"],
  news: ["📰", "#868e96"], other: ["⭐", "#adb5bd"],
};
const KIND_LABEL = { apply: "受付", order: "注文受付", sale: "発売", result: "当落発表", payment: "入金", other: "日時" };
const WEEK = ["日", "月", "火", "水", "木", "金", "土"];
const SWATCHES = [ // 先頭が初期値（大橋和也さんのメンバーカラー：緑）
  ["グリーン（はっすん）", "#1f9d55"], ["ミント", "#1fbf9a"], ["サンシャイン", "#ff9f1c"], ["レモン", "#e0b000"],
  ["ピンク", "#ff5fa2"], ["レッド", "#ff4d4d"], ["パープル", "#9b6bff"], ["ブルー", "#3b8cff"],
];

const state = {
  items: [], meta: null, errors: [],
  tab: "home", filter: LS.get("filter", "all"), q: "",
  applyStatus: LS.get("applyStatus", {}), manual: LS.get("manual", []),
  prevVisit: LS.get("lastVisit", null),
  calMonth: null, calSel: null,
};

const $ = (s, root = document) => root.querySelector(s);
function el(tag, cls, text) {
  const e = document.createElement(tag);
  if (cls) e.className = cls;
  if (text != null) e.textContent = text;
  return e;
}
const safeUrl = (u) => (/^https?:\/\//.test(u || "") ? u : null);

// ============================================================ 日付（常に日本時間）
const JST = 9 * 3600e3;
const toDate = (s) => (s ? new Date(s) : null);
const pad = (n) => String(n).padStart(2, "0");
function jst(d) {
  const x = new Date(d.getTime() + JST);
  return { y: x.getUTCFullYear(), mo: x.getUTCMonth() + 1, d: x.getUTCDate(), w: x.getUTCDay(), h: x.getUTCHours(), mi: x.getUTCMinutes() };
}
const jstDate = (y, mo, d) => new Date(Date.UTC(y, mo - 1, d) - JST); // 日本時間のその日0時
function fmtDate(d, withTime = true) {
  if (!d) return "";
  const j = jst(d);
  const base = `${j.mo}/${j.d}(${WEEK[j.w]})`;
  return withTime ? `${base} ${pad(j.h)}:${pad(j.mi)}` : base;
}
const fmtTime = (d) => { const j = jst(d); return `${pad(j.h)}:${pad(j.mi)}`; };
const dayKey = (d) => { const j = jst(d); return `${j.y}-${pad(j.mo)}-${pad(j.d)}`; };
const todayStart = () => { const j = jst(new Date()); return jstDate(j.y, j.mo, j.d); };
const hasTime = (it) => it.event_start && !it.all_day && !/T00:00:00/.test(it.event_start);
function leftParts(ms) {
  const m = Math.floor(ms / 60000);
  if (m < 60) return [m, "分"];
  const h = Math.floor(m / 60);
  if (h < 48) return [h, "時間"];
  return [Math.floor(h / 24), "日"];
}
const leftText = (ms) => { const [n, u] = leftParts(ms); return `あと${n}${u}`; };

// ============================================================ データ
async function loadJSON(path) {
  const res = await fetch(path, { cache: "no-cache" });
  if (!res.ok) throw new Error(`${path}: ${res.status}`);
  return res.json();
}

async function load() {
  const btn = $("#reload");
  btn.classList.add("is-spin");
  try {
    const [items, meta, errors] = await Promise.all([
      loadJSON("data/items.json"), loadJSON("data/meta.json"), loadJSON("data/errors.json").catch(() => ({ errors: [] })),
    ]);
    state.items = items.items;
    state.meta = meta;
    state.errors = errors.errors || [];
    const ok = meta.sources.filter((s) => s.ok).length;
    $("#updated").textContent = `最終チェック ${fmtDate(toDate(meta.generated_at))}・情報源 ${ok}/${meta.sources.length}・${state.items.length}件`;
  } catch (e) {
    $("#updated").textContent = "データを読み込めませんでした（電波を確認してね）";
    console.error(e);
  }
  btn.classList.remove("is-spin");
  render();
  LS.set("lastVisit", new Date().toISOString());
}

function allItems() {
  const manual = state.manual.map((m) => ({ ...m, reliability: "unverified", source_name: "自分で追加", relevance: "self", importance: 4 }));
  return [...manual, ...state.items];
}
const isNew = (it) => {
  const fs = toDate(it.first_seen);
  if (!fs) return false;
  return state.prevVisit ? fs > new Date(state.prevVisit) : Date.now() - fs < 86400e3;
};
const catOf = (it) => CAT[it.category] || CAT.other;
const catName = (it) => state.meta?.categories?.[it.category] || it.category;
function youtubeThumb(url) {
  const m = (url || "").match(/(?:v=|\/shorts\/|youtu\.be\/)([\w-]{11})/);
  return m ? `https://i.ytimg.com/vi/${m[1]}/mqdefault.jpg` : null;
}
function uniqBy(list, keyFn) {
  const seen = new Set();
  return list.filter((x) => { const k = keyFn(x); if (seen.has(k)) return false; seen.add(k); return true; });
}

// ============================================================ オリジナルの飾り（本人には似せない記号的なモチーフのみ）
const SHAPE = {
  leaf: '<path d="M0 0C6-10 18-10 24 0C18 10 6 10 0 0Z"/><path d="M2 0H21" fill="none" stroke="rgba(255,255,255,.55)" stroke-width="1.2" stroke-linecap="round"/>',
  heart: '<path d="M10 18C-6 8 2-4 10 4C18-4 26 8 10 18Z"/>',
  sparkle: '<path d="M10 0L12.4 7.6L20 10L12.4 12.4L10 20L7.6 12.4L0 10L7.6 7.6Z"/>',
};
const use = (name, x, y, { s = 1, r = 0, o = 1, cls = "", fill = "" } = {}) =>
  `<g class="${cls}" transform="translate(${x} ${y}) rotate(${r}) scale(${s})" opacity="${o}"${fill ? ` fill="${fill}"` : ""}>${SHAPE[name]}</g>`;
const ART = {
  hero: `<svg viewBox="0 0 220 150" aria-hidden="true" fill="#fff">
    ${use("leaf", 18, 112, { s: 1.5, r: -32, o: .28, cls: "float" })}
    ${use("leaf", 150, 18, { s: 1.2, r: 38, o: .3, cls: "float d2" })}
    ${use("leaf", 176, 124, { s: 1.1, r: -8, o: .25, cls: "float d3" })}
    ${use("heart", 66, 22, { s: .9, o: .42, cls: "float d2" })}
    ${use("heart", 118, 100, { s: .7, o: .35, cls: "float" })}
    ${use("sparkle", 96, 50, { s: 1, o: .9, cls: "twinkle" })}
    ${use("sparkle", 196, 64, { s: .7, o: .85, cls: "twinkle d2" })}
    ${use("sparkle", 40, 58, { s: .55, o: .8, cls: "twinkle d3" })}
    ${use("sparkle", 140, 70, { s: .4, o: .7, cls: "twinkle" })}
  </svg>`,
  empty: `<svg viewBox="0 0 120 92" aria-hidden="true">
    <ellipse cx="60" cy="84" rx="42" ry="6" style="fill:var(--oshi-soft)"/>
    <circle cx="60" cy="44" r="30" style="fill:var(--oshi)"/>
    <circle cx="60" cy="44" r="21" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="2"/>
    <circle cx="60" cy="44" r="12" fill="none" stroke="#fff" stroke-opacity=".45" stroke-width="2"/>
    ${use("heart", 50, 35, { s: 1, fill: "#fff" })}
    <g style="fill:var(--oshi)">${use("leaf", 24, 80, { s: 1.1, r: -40 })}${use("leaf", 96, 80, { s: 1.1, r: -140 })}</g>
    ${use("sparkle", 92, 6, { s: .8, fill: "#ffd43b", cls: "twinkle" })}
    ${use("sparkle", 16, 20, { s: .55, fill: "#ffd43b", cls: "twinkle d2" })}
  </svg>`,
  corner: `<svg viewBox="0 0 70 50" aria-hidden="true" style="fill:var(--oshi)">
    ${use("sparkle", 40, 4, { s: .9, o: .9, cls: "twinkle" })}
    ${use("sparkle", 22, 22, { s: .5, o: .6, cls: "twinkle d2" })}
    ${use("heart", 50, 28, { s: .6, o: .45 })}
  </svg>`,
};
// 固定の文字列（利用者のデータは含まない）だけを SVG として組み立てる
function art(name, cls) {
  const doc = new DOMParser().parseFromString(ART[name].replace("<svg ", '<svg xmlns="http://www.w3.org/2000/svg" '), "image/svg+xml");
  const svg = document.importNode(doc.documentElement, true);
  svg.setAttribute("class", cls || `art art--${name}`);
  return svg;
}

// ============================================================ 部品
function badges(it, { showNew = true } = {}) {
  const box = el("div", "card__meta");
  const rel = state.meta?.reliability_labels || { official: "公式", press: "報道", unverified: "未確認" };
  if (showNew && isNew(it)) box.append(el("span", "badge badge--new", "NEW"));
  box.append(el("span", `badge badge--${it.reliability}`, rel[it.reliability] || it.reliability));
  box.append(el("span", "badge", `${catOf(it)[0]} ${catName(it)}`));
  if (it.relevance === "self") box.append(el("span", "badge badge--self", "本人"));
  const h = el("span", "hearts", "♥".repeat(Math.max(1, it.importance || 1)));
  h.title = `重要度 ${it.importance}/5`;
  box.append(h);
  return box;
}

function whenText(it) {
  const s = toDate(it.event_start), e = toDate(it.event_end);
  if (s) {
    let t = fmtDate(s, hasTime(it));
    if (e && dayKey(e) !== dayKey(s)) t += ` 〜 ${fmtDate(e, false)}`;
    return `📅 ${t}`;
  }
  return it.published ? `掲載 ${fmtDate(toDate(it.published), false)}` : "";
}

// 発売中か（「発売中」と書かれている／先着の発売が始まっていて終わりが無い）
function isOngoing(d) {
  if (d.onsale) return true;
  if (d.kind !== "sale" || d.end || !d.start) return false;
  const st = toDate(d.start);
  return st <= Date.now() && Date.now() - st < 45 * 86400e3;
}
// 一番近い「これから」の日時。無ければ発売中のもの（at は null）
function nextDeadline(it) {
  const now = Date.now();
  let best = null, ongoing = null;
  for (const d of it.deadlines || []) {
    if (isOngoing(d)) { ongoing = ongoing || { at: null, what: "発売中", kind: d.kind, d }; continue; }
    for (const [t, what] of [[d.start, "開始"], [d.end, "締切"]]) {
      const x = toDate(t);
      if (x && x > now && (!best || x < best.at)) best = { at: x, what, kind: d.kind, d };
    }
  }
  return ongoing || best;
}
const ndTime = (nd) => (nd.at ? nd.at.getTime() : Date.now());
// 「発売 大阪公演・チケットぴあ」のような見出し
function dlName(d) {
  const extra = [d.target, d.vendor].filter(Boolean).join("・");
  return (KIND_LABEL[d.kind] || "日時") + (extra ? ` ${extra}` : "");
}
function dlWhen(d) {
  const ds = toDate(d.start), de = toDate(d.end);
  if (d.onsale) return "発売中（なくなり次第終了）";
  if (isOngoing(d)) return `${fmtDate(ds)}〜 発売中`;
  if (ds && de) return `${fmtDate(ds)} 〜 ${fmtDate(de)}`;
  if (de) return `〜 ${fmtDate(de)}`;
  return `${fmtDate(ds)} 〜`;
}
function dlLink(d) {
  const u = safeUrl(d.url);
  if (!u) return null;
  const a = el("a", "dl-link", "購入ページ↗");
  a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer";
  a.onclick = (e) => e.stopPropagation();
  return a;
}

function card(it, opts = {}) {
  const c = el("div", "card" + ((it.importance || 0) >= 4 ? " is-high" : "") + (state.applyStatus[it.id] ? " is-done" : ""));
  c.append(badges(it, opts));
  c.append(el("p", "card__title", it.title));
  const w = whenText(it);
  if (w) c.append(el("p", "card__when", `${w}　${it.source_name || ""}`));
  if (["youtube", "stream"].includes(it.category)) {
    const src = youtubeThumb(it.url);
    if (src) { const img = el("img", "card__thumb"); img.loading = "lazy"; img.alt = ""; img.src = src; c.append(img); }
  }
  const nd = nextDeadline(it);
  if (nd) c.append(el("span", "card__dl", nd.at ? `⏰ ${KIND_LABEL[nd.kind] || ""}${nd.what} ${fmtDate(nd.at)}・${leftText(nd.at - Date.now())}` : `🟢 ${dlName(nd.d)} 発売中`));
  c.onclick = () => openSheet(it);
  return c;
}

function tlItem(it, opts) {
  const li = el("li", "item");
  const icon = el("span", "tl__icon", catOf(it)[0]);
  icon.style.setProperty("--c", catOf(it)[1]);
  li.append(icon, card(it, opts));
  return li;
}

function emptyBox(tag, text) {
  const e = el(tag, "empty");
  e.append(art("empty"), el("span", "empty__text", text));
  return e;
}
function emptyLi(text) { return emptyBox("li", text); }

// ============================================================ ホーム
function renderHome() {

  // 次のビッグイベント
  const today = todayStart();
  const big = allItems()
    .filter((it) => ["live", "stage", "movie", "event"].includes(it.category) && it.event_start && ["self", "group"].includes(it.relevance) && it.reliability === "official")
    .filter((it) => (toDate(it.event_end) || toDate(it.event_start)) >= today)
    .sort((a, b) => toDate(a.event_start) - toDate(b.event_start))[0];
  const box = $("#home-big");
  box.replaceChildren();
  if (big) {
    const s = toDate(big.event_start);
    const days = Math.ceil((s - today) / 86400e3);
    const ongoing = days <= 0;
    const b = el("div", "big");
    const cnt = el("div", "big__count");
    cnt.style.setProperty("--p", `${ongoing ? 100 : Math.max(6, 100 - Math.min(days, 60) / 60 * 100)}%`);
    if (ongoing) cnt.append(el("div", "big__num", "NOW"), el("div", "big__unit", "開催中！"));
    else cnt.append(el("div", "big__unit", "あと"), el("div", "big__num", String(days)), el("div", "big__unit", "日"));
    const txt = el("div");
    txt.append(el("p", "big__label", `${catOf(big)[0]} 次のビッグイベント`), el("p", "big__title", big.title), el("p", "big__date", whenText(big)));
    b.append(cnt, txt, art("corner"));
    b.onclick = () => openSheet(big);
    box.append(b);
  }

  // 今日の出演（今日が無ければ次の日）
  const sched = uniqBy(allItems().filter((it) => it.event_start && ["self", "group"].includes(it.relevance) && !["ticket"].includes(it.category)), (x) => x.title + x.event_start);
  let target = today;
  let list = sched.filter((it) => dayKey(toDate(it.event_start)) === dayKey(today));
  if (!list.length) {
    const next = sched.map((it) => toDate(it.event_start)).filter((d) => d > today).sort((a, b) => a - b)[0];
    if (next) { const j = jst(next); target = jstDate(j.y, j.mo, j.d); list = sched.filter((it) => dayKey(toDate(it.event_start)) === dayKey(target)); }
  }
  list.sort((a, b) => (hasTime(a) ? toDate(a.event_start) : 0) - (hasTime(b) ? toDate(b.event_start) : 0));
  $("#today-label").textContent = dayKey(target) === dayKey(today) ? fmtDate(today, false) : `次は ${fmtDate(target, false)}`;
  const ul = el("ul", "today");
  const now = Date.now();
  for (const it of list.slice(0, 10)) {
    const li = el("li");
    const s = toDate(it.event_start);
    li.append(el("span", "today__time", hasTime(it) ? fmtTime(s) : catOf(it)[0]));
    const t = el("span", "today__title", `${it.relevance === "self" ? "★ " : ""}${it.title}`);
    t.append(el("small", "", `${catOf(it)[0]} ${catName(it)}`));
    li.append(t);
    if (hasTime(it) && s - now > 0 && s - now <= 3600e3) li.append(el("span", "tag-soon", "まもなく"));
    else if (hasTime(it) && now - s > 2 * 3600e3) { li.classList.add("is-past"); li.append(el("span")); }
    else li.append(el("span"));
    li.onclick = () => openSheet(it);
    ul.append(li);
  }
  if (!list.length) ul.append(emptyLi("出演予定はまだ見つかっていません"));
  $("#home-today").replaceChildren(ul);

  // チャンス
  const chances = deadlineItems().filter((it) => !state.applyStatus[it.id]).slice(0, 8);
  const hs = $("#home-chance");
  hs.replaceChildren();
  for (const it of chances) {
    const nd = nextDeadline(it);
    const c = el("div", "chance" + (nd.at ? "" : " is-onsale"));
    if (nd.at) {
      const [n, u] = leftParts(nd.at - Date.now());
      c.append(el("span", "chance__left", `${KIND_LABEL[nd.kind] || ""}${nd.what}まで`));
      const num = el("span", "chance__num", String(n)); num.append(el("small", "", u));
      c.append(num, el("span", "chance__kind", `${catOf(it)[0]} ${fmtDate(nd.at)}`));
    } else {
      c.append(el("span", "chance__left", "いま申し込めます"), el("span", "chance__num chance__num--on", "発売中"), el("span", "chance__kind", `🎫 ${[nd.d.target, nd.d.vendor].filter(Boolean).join("・")}`));
    }
    c.append(el("span", "chance__title", it.title));
    c.onclick = () => openSheet(it);
    hs.append(c);
  }
  if (!chances.length) hs.append(emptyBox("div", "いま受付中の締切はありません🍵"));

  // 今週
  const wk = $("#home-week");
  wk.replaceChildren();
  const byDay = groupByDay(allItems());
  for (let i = 0; i < 7; i++) {
    const d = new Date(today.getTime() + i * 86400e3);
    const j = jst(d);
    const b = el("button", "wday" + (i === 0 ? " is-today" : ""));
    b.append(el("span", "wday__dow" + (j.w === 0 ? " sun" : j.w === 6 ? " sat" : ""), WEEK[j.w]), el("span", "wday__d", String(j.d)), dots(byDay.get(dayKey(d)) || [], 4));
    b.onclick = () => { state.calMonth = [j.y, j.mo]; state.calSel = dayKey(d); switchTab("calendar"); };
    wk.append(b);
  }

  // 新着
  const fresh = sortedNew(allItems()).slice(0, 5);
  $("#home-new").replaceChildren(...(fresh.length ? fresh.map((it) => tlItem(it)) : [emptyLi("まだ情報がありません")]));
}

function dots(items, max) {
  const box = el("span", "dots");
  const cats = [...new Set(items.map((it) => it.category))].slice(0, max);
  for (const c of cats) { const d = el("i", "dot"); d.style.setProperty("--c", (CAT[c] || CAT.other)[1]); box.append(d); }
  return box;
}

function groupByDay(items) {
  const map = new Map();
  for (const it of uniqBy(items.filter((x) => x.event_start), (x) => x.title + x.event_start)) {
    const s = toDate(it.event_start), e = toDate(it.event_end) || s;
    // 複数日のもの（公演期間など）は各日に入れる（最大40日）
    for (let t = s.getTime(), n = 0; t <= e.getTime() && n < 40; t += 86400e3, n++) {
      const k = dayKey(new Date(t));
      if (!map.has(k)) map.set(k, []);
      map.get(k).push(it);
    }
  }
  return map;
}

// ============================================================ カレンダー
function renderCalendar() {
  if (!state.calMonth) { const j = jst(new Date()); state.calMonth = [j.y, j.mo]; }
  if (!state.calSel) state.calSel = dayKey(new Date());
  const [y, mo] = state.calMonth;
  $("#cal-month").textContent = `${y}年 ${mo}月`;
  const byDay = groupByDay(allItems());
  const first = jstDate(y, mo, 1);
  const startW = jst(first).w;
  const grid = $("#cal-grid");
  grid.replaceChildren();
  const todayK = dayKey(new Date());
  for (let i = 0; i < 42; i++) {
    const d = new Date(first.getTime() + (i - startW) * 86400e3);
    const j = jst(d);
    if (i >= 35 && j.mo !== mo) break;
    const k = dayKey(d);
    const items = byDay.get(k) || [];
    const b = el("button", "cday" + (j.mo !== mo ? " is-out" : "") + (k === todayK ? " is-today" : "") + (k === state.calSel ? " is-sel" : ""));
    b.append(el("span", "cday__n" + (j.w === 0 ? " sun" : j.w === 6 ? " sat" : ""), String(j.d)), dots(items, 4));
    if (items.some((it) => it.relevance === "self")) b.append(el("span", "cday__star", "★"));
    b.onclick = () => { state.calSel = k; if (j.mo !== mo) state.calMonth = [j.y, j.mo]; renderCalendar(); };
    grid.append(b);
  }
  const lg = $("#cal-legend");
  lg.replaceChildren();
  for (const c of ["tv", "radio", "magazine", "live", "movie", "ticket"]) {
    const s = el("span"); const d = el("i", "dot"); d.style.setProperty("--c", CAT[c][1]);
    s.append(d, state.meta?.categories?.[c] || c); lg.append(s);
  }
  const s2 = el("span", "", "★ 本人出演"); lg.append(s2);

  const [sy, sm, sd] = state.calSel.split("-").map(Number);
  $("#cal-day-title").textContent = `${fmtDate(jstDate(sy, sm, sd), false)} の予定`;
  const list = (byDay.get(state.calSel) || []).slice().sort((a, b) => (a.event_start || "").localeCompare(b.event_start || ""));
  $("#cal-day-list").replaceChildren(...(list.length ? list.map((it) => tlItem(it, { showNew: false })) : [emptyLi("この日の予定は見つかっていません")]));
}

// ============================================================ タイムライン
const FILTERS = [
  ["all", "すべて", () => true],
  ["important", "♥ 重要", (it) => it.importance >= 4],
  ["self", "★ 本人", (it) => it.relevance === "self"],
  ["apply", "🎫 チケット・応募", (it) => ["ticket", "apply", "campaign"].includes(it.category)],
  ["official", "✅ 公式のみ", (it) => it.reliability === "official"],
  ["tvradio", "📺 TV・ラジオ", (it) => ["tv", "radio"].includes(it.category)],
  ["magazine", "📖 雑誌", (it) => it.category === "magazine"],
  ["movie", "🎬 映画・舞台", (it) => ["movie", "stage"].includes(it.category)],
  ["youtube", "▶️ YouTube", (it) => ["youtube", "stream"].includes(it.category)],
  ["press", "📰 報道", (it) => it.reliability === "press"],
];

function sortedNew(list) {
  return list.slice().sort((a, b) =>
    (b.first_seen || "").slice(0, 13).localeCompare((a.first_seen || "").slice(0, 13)) ||
    (b.importance || 0) - (a.importance || 0) ||
    (b.published || b.event_start || "").localeCompare(a.published || a.event_start || ""));
}

function renderTimeline() {
  const chips = $("#chips");
  chips.replaceChildren();
  for (const [key, label] of FILTERS) {
    const c = el("button", "chip" + (key === state.filter ? " is-on" : ""), label);
    c.onclick = () => { state.filter = key; LS.set("filter", key); renderTimeline(); };
    chips.append(c);
  }
  const f = (FILTERS.find((x) => x[0] === state.filter) || FILTERS[0])[2];
  const q = state.q.trim().toLowerCase();
  const list = sortedNew(allItems().filter(f).filter((it) => !q || `${it.title} ${it.summary || ""} ${it.source_name || ""}`.toLowerCase().includes(q))).slice(0, 200);
  const root = $("#timeline");
  root.replaceChildren();
  const todayK = dayKey(new Date());
  const yestK = dayKey(new Date(Date.now() - 86400e3));
  let cur = null, ul = null;
  for (const it of list) {
    const k = it.first_seen ? dayKey(toDate(it.first_seen)) : "";
    if (k !== cur || !ul) {
      cur = k;
      const label = k === todayK ? "今日みつけた" : k === yestK ? "きのう" : it.first_seen ? fmtDate(toDate(it.first_seen), false) : "";
      ul = el("ul", "tl");
      ul.append(el("li", "tl-day", label));
      root.append(ul);
    }
    ul.append(tlItem(it));
  }
  if (!list.length) root.append(emptyBox("p", "該当する情報はありません"));
}

// ============================================================ 締切
function deadlineItems() {
  // 同じ締切が複数の告知に載っている場合は、チケットの告知を代表にする
  const pri = (it) => (it.category === "ticket" ? 0 : it.category === "apply" ? 1 : 2);
  return uniqBy(allItems().filter((it) => nextDeadline(it)).sort((a, b) => pri(a) - pri(b)), (it) => (it.deadlines || []).map((d) => d.kind + d.start + d.end).join("|") || it.id)
    .sort((a, b) => ndTime(nextDeadline(a)) - ndTime(nextDeadline(b)));
}

function segToggle(it, onChange) {
  const box = el("div", "seg");
  for (const [v, label] of [["", "まだ"], ["applied", "申込済🎉"], ["skip", "見送り"]]) {
    const b = el("button", (state.applyStatus[it.id] || "") === v ? "is-on" : "", label);
    b.type = "button";
    b.dataset.v = v;
    b.onclick = (ev) => {
      ev.stopPropagation();
      if (v) state.applyStatus[it.id] = v; else delete state.applyStatus[it.id];
      LS.set("applyStatus", state.applyStatus);
      box.querySelectorAll("button").forEach((x) => x.classList.toggle("is-on", x === b));
      if (v === "applied") { confetti(); toast("申込おつかれさま！当たりますように🍀"); }
      updateBadge();
      onChange?.(v);
    };
    box.append(b);
  }
  return box;
}

function renderDeadline() {
  const all = deadlineItems();
  const applied = all.filter((it) => state.applyStatus[it.id] === "applied").length;
  const open = all.filter((it) => !state.applyStatus[it.id]).length;
  const soon = all.filter((it) => !state.applyStatus[it.id] && ndTime(nextDeadline(it)) - Date.now() < 3 * 86400e3).length;
  const st = $("#stats");
  st.replaceChildren();
  for (const [n, l] of [[open, "まだ"], [soon, "3日以内"], [applied, "申込済"]]) {
    const s = el("div", "stat"); s.append(el("b", "", String(n)), el("span", "", l)); st.append(s);
  }
  const hide = $("#hide-done").checked;
  const list = all.filter((it) => !(hide && state.applyStatus[it.id]));
  const ul = $("#list-deadline");
  ul.replaceChildren();
  const now = Date.now();
  for (const it of list) {
    const nd = nextDeadline(it);
    const li = el("li", "dcard" + (state.applyStatus[it.id] ? " is-done" : ""));
    const cnt = el("div", "dcard__count");
    if (nd.at) {
      const ms = nd.at - now;
      const [n, u] = leftParts(ms);
      if (ms < 86400e3) cnt.classList.add("is-urgent");
      cnt.append(el("small", "", `${nd.what}まで`), el("b", "", String(n)), el("small", "", u));
    } else {
      cnt.classList.add("is-onsale");
      cnt.append(el("small", "", "いま"), el("b", "", "発売中"), el("small", "", "先着"));
    }
    const body = el("div");
    body.append(badges(it, { showNew: false }));
    const t = el("p", "dcard__title", it.title);
    t.onclick = () => openSheet(it);
    body.append(t);
    const rows = el("ul", "dl-rows");
    for (const d of it.deadlines || []) {
      const ds = toDate(d.start), de = toDate(d.end);
      const r = el("li");
      r.append(el("b", "", dlName(d)), el("span", "", dlWhen(d)));
      const lk = dlLink(d); if (lk) r.append(lk);
      if (isOngoing(d)) r.classList.add("is-on");
      else if ((de || ds) && (de || ds) < now) r.classList.add("is-past");
      rows.append(r);
    }
    body.append(rows, segToggle(it, () => li.classList.toggle("is-done", !!state.applyStatus[it.id])));
    li.append(cnt, body);
    ul.append(li);
  }
  if (!list.length) ul.append(emptyLi("これから受付・発売の情報はありません🍵"));
}

function updateBadge() {
  const soon = deadlineItems().filter((it) => !state.applyStatus[it.id] && ndTime(nextDeadline(it)) - Date.now() < 3 * 86400e3).length;
  const b = $("#badge-deadline");
  b.hidden = !soon;
  b.textContent = soon;
}

// ============================================================ 設定
function applyTheme(color) {
  document.documentElement.style.setProperty("--oshi", color);
  document.querySelector('meta[name="theme-color"]').content = color;
}

function renderSettings() {
  const sw = $("#swatches");
  sw.replaceChildren();
  const cur = LS.get("oshi", SWATCHES[0][1]);
  for (const [name, color] of SWATCHES) {
    const b = el("button", "swatch" + (color === cur ? " is-on" : ""));
    b.style.setProperty("--c", color);
    b.title = name; b.setAttribute("aria-label", name);
    b.onclick = () => { LS.set("oshi", color); applyTheme(color); renderSettings(); toast(`推し色を「${name}」にしました`); };
    sw.append(b);
  }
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
  const recent = state.errors.slice(-15).reverse();
  for (const e of recent) er.append(el("li", "", `${fmtDate(toDate(e.at))} [${e.source}] ${e.message}`));
  if (!recent.length) er.append(el("li", "", "エラーはありません✨"));
}

// ============================================================ 詳細シート
function openSheet(it) {
  const body = $("#sheet-body");
  body.replaceChildren();
  body.append(el("div", "sheet__grab"), badges(it, { showNew: false }), el("h2", "sheet__title", it.title));
  if (["youtube", "stream"].includes(it.category)) {
    const src = youtubeThumb(it.url);
    if (src) { const img = el("img", "card__thumb"); img.alt = ""; img.src = src; body.append(img); }
  }
  const rows = el("ul", "sheet__rows");
  const row = (k, v) => { if (!v) return null; const li = el("li"); li.append(el("span", "", k), el("span", "", v)); rows.append(li); return li; };
  const w = whenText(it).replace(/^📅 /, "");
  row("日時", it.event_start ? w : "");
  row("掲載日", it.published ? fmtDate(toDate(it.published), false) : "");
  for (const d of it.deadlines || []) {
    const li = row(dlName(d), dlWhen(d));
    const lk = dlLink(d); if (li && lk) li.lastChild.append(" ", lk);
  }
  row("情報元", it.source_name);
  row("取得日時", it.first_seen ? fmtDate(toDate(it.first_seen)) : "");
  if (it.memo) row("メモ", it.memo);
  // 公式ページの本文はメニュー等が混ざるので概要としては出さない
  if (it.summary && !String(it.source_id || "").startsWith("starto_news")) row("概要", it.summary.slice(0, 160));
  if (it.also?.length) row("ほかの記事", it.also.map((a) => a.source_name).join("、"));
  body.append(rows);
  if (it.deadlines?.length) body.append(el("p", "note", "※日時は自動で読み取っています。申し込み前に必ず情報元で確認してください。"));
  if (it.deadlines?.length || ["ticket", "apply", "campaign"].includes(it.category)) body.append(segToggle(it, () => render()));

  const act = el("div", "sheet__actions");
  const link = (label, url, ghost) => { const u = safeUrl(url); if (!u) return; const a = el("a", "pill-btn" + (ghost ? " pill-btn--ghost" : ""), label); a.href = u; a.target = "_blank"; a.rel = "noopener noreferrer"; act.append(a); };
  for (const d of it.deadlines || []) if (isOngoing(d) || (toDate(d.start) > Date.now())) { if (d.url && d.vendor) link(`🎫 ${d.target ? d.target + "：" : ""}${d.vendor}で申し込む ↗`, d.url); }
  link("情報元を開く ↗", it.url);
  link("番組・公式ページ ↗", it.related_url, true);
  const ev = icsEvent(it);
  if (ev) { const b = el("button", "pill-btn pill-btn--ghost", "📅 カレンダーに追加"); b.onclick = () => downloadIcs(it, ev); act.append(b); }
  if (it.manual) {
    const del = el("button", "pill-btn pill-btn--ghost", "🗑 削除");
    del.onclick = () => { state.manual = state.manual.filter((m) => m.id !== it.id); LS.set("manual", state.manual); $("#sheet").close(); render(); };
    act.append(del);
  }
  const close = el("button", "pill-btn pill-btn--ghost", "閉じる");
  close.onclick = () => $("#sheet").close();
  act.append(close);
  body.append(act);
  $("#sheet").showModal();
}

// カレンダー登録（.ics）。予定があれば予定、なければ一番近い締切
function icsEvent(it) {
  if (it.event_start) {
    const s = toDate(it.event_start);
    const e = toDate(it.event_end) || new Date(s.getTime() + (hasTime(it) ? 3600e3 : 86400e3));
    return { s, e, allDay: !hasTime(it), title: it.title };
  }
  const nd = nextDeadline(it);
  if (nd && nd.at) return { s: nd.at, e: new Date(nd.at.getTime() + 1800e3), allDay: false, title: `【${KIND_LABEL[nd.kind] || ""}${nd.what}】${it.title}` };
  return null;
}
function downloadIcs(it, ev) {
  const utc = (d) => d.toISOString().replace(/[-:]/g, "").replace(/\.\d{3}/, "");
  const ymd = (d) => { const j = jst(d); return `${j.y}${pad(j.mo)}${pad(j.d)}`; };
  const esc = (s) => String(s).replace(/[\\;,]/g, (m) => "\\" + m).replace(/\n/g, "\\n");
  const lines = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//hassun-radar//JA", "BEGIN:VEVENT",
    `UID:${it.id}@hassun-radar`, `DTSTAMP:${utc(new Date())}`,
    ev.allDay ? `DTSTART;VALUE=DATE:${ymd(ev.s)}` : `DTSTART:${utc(ev.s)}`,
    ev.allDay ? `DTEND;VALUE=DATE:${ymd(new Date(Math.max(ev.e, ev.s.getTime() + 86400e3)))}` : `DTEND:${utc(ev.e)}`,
    `SUMMARY:${esc(ev.title)}`, `DESCRIPTION:${esc(`${it.source_name || ""} ${safeUrl(it.url) || ""}`)}`];
  if (safeUrl(it.url)) lines.push(`URL:${it.url}`);
  if (!ev.allDay) lines.push("BEGIN:VALARM", "TRIGGER:-PT1H", "ACTION:DISPLAY", `DESCRIPTION:${esc(ev.title)}`, "END:VALARM");
  lines.push("END:VEVENT", "END:VCALENDAR");
  const blob = new Blob([lines.join("\r\n")], { type: "text/calendar" });
  const a = el("a"); a.href = URL.createObjectURL(blob); a.download = "hassun-radar.ics"; a.click();
  setTimeout(() => URL.revokeObjectURL(a.href), 5000);
}

// ============================================================ 演出
function toast(text) {
  const t = $("#toast");
  t.textContent = text; t.hidden = false;
  clearTimeout(toast.timer);
  toast.timer = setTimeout(() => (t.hidden = true), 2200);
}
function confetti() {
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) return;
  const colors = [getComputedStyle(document.documentElement).getPropertyValue("--oshi"), "#ff5fa2", "#ffd43b", "#4dabf7", "#69db7c"];
  for (let i = 0; i < 40; i++) {
    const c = el("i", "confetti");
    c.style.left = Math.random() * 100 + "vw";
    c.style.background = colors[i % colors.length];
    c.style.setProperty("--dx", (Math.random() * 120 - 60) + "px");
    c.style.setProperty("--rot", (Math.random() * 720) + "deg");
    c.style.animationDuration = (1.2 + Math.random() * 1.2) + "s";
    c.style.animationDelay = (Math.random() * 0.25) + "s";
    document.body.append(c);
    setTimeout(() => c.remove(), 3000);
  }
}

// ============================================================ 画面切り替え
function render() {
  renderHome();
  if (state.tab === "calendar") renderCalendar();
  if (state.tab === "timeline") renderTimeline();
  if (state.tab === "deadline") renderDeadline();
  if (state.tab === "settings") renderSettings();
  updateBadge();
}

function switchTab(tab) {
  state.tab = tab;
  document.querySelectorAll(".tab").forEach((b) => b.classList.toggle("is-active", b.dataset.tab === tab));
  document.querySelectorAll(".view").forEach((v) => (v.hidden = v.dataset.view !== tab));
  render();
  window.scrollTo(0, 0);
}

function setupAddDialog() {
  const dlg = $("#add-dialog"), form = $("#add-form");
  const cats = { apply: "応募・観覧募集", ticket: "チケット", campaign: "キャンペーン・CM", stream: "配信", tv: "テレビ", event: "イベント", other: "その他" };
  for (const [k, v] of Object.entries(cats)) { const o = el("option", "", v); o.value = k; form.elements.category.append(o); }
  $("#open-add").onclick = () => { form.reset(); dlg.showModal(); };
  dlg.addEventListener("close", () => {
    if (dlg.returnValue !== "ok") return;
    const f = form.elements;
    const iso = (v) => (v ? new Date(v).toISOString() : null);
    const deadlines = (f.start.value || f.end.value) ? [{ kind: f.category.value === "ticket" ? "sale" : "apply", label: "手動入力", start: iso(f.start.value), end: iso(f.end.value) }] : [];
    state.manual.unshift({ id: "manual-" + Date.now(), manual: true, title: f.title.value, url: f.url.value, category: f.category.value, memo: f.memo.value, deadlines, first_seen: new Date().toISOString() });
    LS.set("manual", state.manual);
    toast("追加しました");
    render();
  });
}

document.addEventListener("DOMContentLoaded", () => {
  $("#hero").prepend(art("hero"));
  applyTheme(LS.get("oshi", SWATCHES[0][1]));
  document.querySelectorAll(".tab").forEach((b) => (b.onclick = () => switchTab(b.dataset.tab)));
  document.querySelectorAll("[data-goto]").forEach((b) => (b.onclick = () => switchTab(b.dataset.goto)));
  $("#reload").onclick = load;
  $("#q").addEventListener("input", (e) => { state.q = e.target.value; renderTimeline(); });
  $("#hide-done").checked = LS.get("hideDone", false);
  $("#hide-done").onchange = (e) => { LS.set("hideDone", e.target.checked); renderDeadline(); };
  $("#cal-prev").onclick = () => { let [y, m] = state.calMonth; m--; if (m < 1) { m = 12; y--; } state.calMonth = [y, m]; renderCalendar(); };
  $("#cal-next").onclick = () => { let [y, m] = state.calMonth; m++; if (m > 12) { m = 1; y++; } state.calMonth = [y, m]; renderCalendar(); };
  // シートの外側タップで閉じる
  for (const d of document.querySelectorAll("dialog")) d.addEventListener("click", (e) => { if (e.target === d) d.close(); });
  setupAddDialog();
  load();
  if ("serviceWorker" in navigator) navigator.serviceWorker.register("sw.js").catch(() => {});
});
