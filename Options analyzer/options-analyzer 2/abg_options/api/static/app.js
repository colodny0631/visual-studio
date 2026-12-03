/* DAISY Options Analyzer - page logic (plain JavaScript, no build step).
 *
 * Files:  app.js      this file: helpers, loading a ticker, quote summary, DTE menu, options chain,
 *                     selected-contract panel, watchlist, auto-refresh
 *         charts.js   SVG charts (OI, volume, IV skew, distribution, P&L) and the heatmap
 *         contract.js Analyze-contract view and Quote view
 *
 * Flow (matches the "Front End flow" diagram):
 *   ticker -> loadTicker() -> /api/load  -> renderSummary + fillDTE + renderChain + charts, heatmap in background
 *   change DTE -> selectExpiry() -> /api/chain
 *   click a chain cell or heatmap tile -> selectContract() -> panel (Analyze | Quote | Trade | Watchlist)
 */
"use strict";
const $ = (s, root = document) => root.querySelector(s);
const $$ = (s, root = document) => [...root.querySelectorAll(s)];
const LOCALE = (() => { try { new Intl.NumberFormat(navigator.language); return navigator.language; } catch { return "en-US"; } })();
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({"&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;"}[c]));
const css = (v) => getComputedStyle(document.documentElement).getPropertyValue(v).trim();
const isNum = (x) => x !== null && x !== undefined && !Number.isNaN(+x);
const fmt = (x, d = 2, sfx = "") => !isNum(x) ? "—" :
  (+x).toLocaleString(LOCALE, {minimumFractionDigits: d, maximumFractionDigits: d}) + sfx;
const sgn = (x, d = 2, sfx = "") => !isNum(x) ? '<span class="muted">—</span>' :
  `<span class="${x > 0 ? "pos" : x < 0 ? "neg" : ""}">${x > 0 ? "+" : ""}${fmt(x, d)}${sfx}</span>`;
const pct = (x, d = 1) => !isNum(x) ? "—" : fmt(x * 100, d) + "%";
const int = (x) => !isNum(x) ? "—" : Math.round(x).toLocaleString(LOCALE);
const big = (x) => { if (!isNum(x)) return "—"; const a = Math.abs(x);
  for (const [d, s] of [[1e12, "T"], [1e9, "B"], [1e6, "M"], [1e3, "K"]]) if (a >= d) return fmt(x / d, 2) + s; return fmt(x, 0); };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const shortDate = (iso) => { const [y, m, d] = String(iso).slice(0, 10).split("-"); return `${MONTHS[+m - 1]} ${+d} '${y.slice(2)}`; };
const strikeFmt = (k) => fmt(k, k % 1 ? 2 : 0);
const tip = (label, text) => `<span data-tip title="${esc(text)}">${label}</span>`;

const state = {
  meta: null, symbol: null, summary: null, menu: [], expiry: null, chain: null, byContract: {},
  sub: "chain", view: "analyzer", heat: null, heatSide: "call", heatMetric: "oi", sel: null, timer: null,
};

// ------------------------------------------------------------------ plumbing
async function api(path, opts) {
  const res = await fetch(path, opts);
  let body = null;
  try { body = await res.json(); } catch { /* not JSON */ }
  if (!res.ok) {
    const err = new Error(body?.error?.message || `HTTP ${res.status}`);
    err.code = body?.error?.code;
    throw err;
  }
  return body;
}
function toast(msg, ms = 7000) { const t = $("#toast"); t.textContent = msg; t.hidden = false; clearTimeout(toast._t); toast._t = setTimeout(() => (t.hidden = true), ms); }
let busyCount = 0;
function busy(on) { busyCount = Math.max(0, busyCount + (on ? 1 : -1)); $("#loading").hidden = busyCount === 0; }
function setAlert(kind, html) {
  const a = $("#alert");
  if (!kind) { a.hidden = true; a.className = "alert"; return; }
  a.className = "alert " + kind; a.innerHTML = html; a.hidden = false;
}

// ------------------------------------------------------------------ init
async function init() {
  const saved = (() => { try { return localStorage.getItem("abg-theme"); } catch { return null; } })();
  if (saved) document.documentElement.dataset.theme = saved;
  $("#theme").addEventListener("click", toggleTheme);
  $("#search").addEventListener("submit", (e) => { e.preventDefault(); loadTicker($("#sym").value); });
  $("#dte").addEventListener("change", (e) => selectExpiry(e.target.value));
  $("#refresh").addEventListener("click", () => refreshLive(true));
  $("#show-all").addEventListener("change", () => selectExpiry(state.expiry, true));
  $$(".tab[data-view]").forEach((b) => b.addEventListener("click", () => showView(b.dataset.view)));
  $$("#subtabs button").forEach((b) => b.addEventListener("click", () => showSub(b.dataset.sub)));
  $$("[data-back]").forEach((b) => b.addEventListener("click", () => showView("analyzer")));
  $("#chain").addEventListener("click", onChainClick);
  $("#wl-refresh").addEventListener("click", loadWatchlist);
  $$("#quick button").forEach((b) => b.addEventListener("click", () => { $("#sym").value = b.dataset.q; loadTicker(b.dataset.q); }));
  try {
    state.meta = await api("/api/meta");
    $("#ver").textContent = "v" + state.meta.version;
    $("#demo-banner").hidden = !state.meta.demo;
  } catch (e) { toast("Server unreachable: " + e.message); }
  if (state.meta?.refresh_seconds > 0) state.timer = setInterval(() => refreshLive(false), state.meta.refresh_seconds * 1000);
  document.addEventListener("keydown", (e) => { if (e.key === "Escape") closePanel(); });
  updateWatchCount();
  const q = new URLSearchParams(location.search).get("s") ||
    (() => { try { return localStorage.getItem("abg-opt-last"); } catch { return null; } })();
  if (q) { $("#sym").value = q; loadTicker(q); } else { $("#sym").focus(); }
}

function toggleTheme() {
  const cur = document.documentElement.dataset.theme || (matchMedia("(prefers-color-scheme: dark)").matches ? "dark" : "light");
  const next = cur === "dark" ? "light" : "dark";
  document.documentElement.dataset.theme = next;
  try { localStorage.setItem("abg-theme", next); } catch {}
  if (state.chain) renderChartsTab(state.chain);       // charts read colours at draw time
  if (state.heat) renderHeatmap();
  window.redrawContract?.();
}

function showView(v) {
  state.view = v;
  $$(".tab[data-view]").forEach((b) => b.classList.toggle("active", b.dataset.view === v || (v !== "watchlist" && b.dataset.view === "analyzer")));
  $$("main.view").forEach((m) => { m.hidden = m.id !== "view-" + v; });
  if (v === "watchlist") loadWatchlist();
  window.scrollTo({top: 0});
}

function showSub(sub) {
  state.sub = sub;
  $$("#subtabs button").forEach((b) => b.classList.toggle("on", b.dataset.sub === sub));
  for (const s of ["chain", "heatmap", "charts"]) $("#sub-" + s).hidden = s !== sub;
  $("#chain-toggles").hidden = sub !== "chain";
  if (sub === "charts" && state.chain) renderChartsTab(state.chain);
  if (sub === "heatmap") { if (!state.heat) loadHeatmap(); else renderHeatmap(); }
}

// ------------------------------------------------------------------ 1. user enters ticker
async function loadTicker(raw) {
  raw = String(raw || "").trim().toUpperCase();
  if (!raw) { setAlert("bad", "Type a ticker first, for example AAPL, SPY or SPX"); return; }
  busy(true);
  closePanel();
  try {
    const d = await api(`/api/load/${encodeURIComponent(raw)}`);
    setAlert(null);
    state.symbol = d.symbol; state.summary = d.summary; state.menu = d.menu; state.heat = null;
    $("#sym").value = raw;
    try { localStorage.setItem("abg-opt-last", raw); } catch {}
    history.replaceState(null, "", `?s=${encodeURIComponent(raw)}`);
    $("#empty").hidden = true; $("#content").hidden = false;
    fillDTE(d.menu, d.chain.expiry);
    renderSummary($("#summary"), d.summary);
    setChain(d.chain);
    showView("analyzer");
    showSub(state.sub);
    checkFreshness(d.summary);
    loadHeatmap();                                   // in the background, so the tab is ready when opened
  } catch (e) {
    // "Invalid ticker or old data -> ask for a new ticker"
    if (e.code === "invalid_ticker" || e.code === "no_options") {
      setAlert("bad", `${esc(e.message)} Search a new ticker`);
    } else {
      setAlert("bad", `Couldn't load ${esc(raw)}: ${esc(e.message)}`);
    }
    $("#sym").focus(); $("#sym").select();
  } finally { busy(false); }
}

function checkFreshness(s) {
  const m = s.market || {};
  if (m.stale) {
    setAlert("stale", `The ${esc(s.symbol)} quote is ${Math.round(m.age_minutes)} minutes old although the market is open, ` +
      `so the data may be out of date. <button class="btn small" onclick="refreshLive(true)">Refresh</button> or search a new ticker`);
  } else if ($("#alert").classList.contains("stale")) setAlert(null);
  const on = m.open && state.meta?.refresh_seconds > 0;
  $("#live .pulse").classList.toggle("off", !on);
  const t = m.quote_time ? new Date(m.quote_time * 1000).toLocaleTimeString(LOCALE, {hour: "numeric", minute: "2-digit", timeZone: "America/New_York"}) + " ET" : "";
  $("#live-text").textContent = on ? `Live · updates every ${state.meta.refresh_seconds}s · ${t}` : `Market closed · as of ${t}`;
  $("#refresh").disabled = false;
}

// ------------------------------------------------------------------ quote summary
/* A "tile" is a small labelled number.  `fn` is the short footnote under it (plain words, no full stop). */
const tileHTML = (label, value, fn = "", cls = "") =>
  `<div class="tile ${cls}"><span>${label}</span><b>${value}</b>${fn ? `<div class="fn">${fn}</div>` : ""}</div>`;

function renderSummary(el, s) {
  const m = s.market || {};
  const ext = s.ext ? `<span class="ext">${esc(s.ext.label)} <b>${fmt(s.ext.price)}</b> ${sgn(s.ext.pct, 2, "%")}</span>` : "";
  const ivSaved = s.iv_history_days >= 20;
  el.innerHTML = `
    <div class="sum-hero">
      <div class="sum-id">
        <span class="sym">${esc(s.symbol.replace("^", ""))}</span><span class="name">${esc(s.name)}</span>
        <div class="sum-price"><div class="big">${fmt(s.price)}</div>
          <span class="chg">${sgn(s.change)} (${sgn(s.pct, 2, "%")})</span>${ext}</div>
        <div class="tags">
          <span class="badge">${esc(s.type || "—")}</span>
          <span class="badge" title="Exercise style of this underlying's options">${esc(s.exercise)}</span>
          <span class="badge"><span class="dot" style="background:${m.open ? "var(--good)" : "var(--neutral)"}"></span>${m.open ? "Market open" : "Market closed"}</span>
        </div>
      </div>
      <div class="hero-quote">
        <div><span>Bid</span><b>${fmt(s.bid)}</b></div>
        <div><span>Ask</span><b>${fmt(s.ask)}</b></div>
        <div><span>Volume</span><b>${big(s.volume)}</b></div>
      </div>
    </div>
    <div class="sum-groups">
      <div class="sum-group"><div class="group-title">Session</div><div class="tiles">
        ${tileHTML("Open", fmt(s.open))}${tileHTML("High", fmt(s.high))}${tileHTML("Low", fmt(s.low))}
        ${tileHTML(esc(s.close_label), fmt(s.close))}
        ${tileHTML("52-week range", `${fmt(s.week52_low)} – ${fmt(s.week52_high)}`, "", "wide")}
      </div></div>
      <div class="sum-group"><div class="group-title">Volatility</div><div class="tiles">
        ${tileHTML("Current IV", pct(s.iv), s.iv_expiry ? `at the money, ${s.iv_dte}-day expiry` : "")}
        ${tileHTML(tip("IV Rank", `Source: ${s.iv_rank_source}`), fmt(s.iv_rank, 0),
          ivSaved ? "where today's IV sits in its 1-year range" : "vs 1-year realized vol until 20 days of IV are saved")}
        ${tileHTML("IV Change", isNum(s.iv_change) ? sgn(s.iv_change * 100, 1, " pts") : "—",
          isNum(s.iv_change) ? "since the last session" : "starts after one saved session")}
        ${tileHTML("52-week IV", `${pct(s.iv52_low, 0)} – ${pct(s.iv52_high, 0)}`, ivSaved ? "lowest and highest IV this year" : "realized-vol range for now")}
        ${tileHTML("25Δ Skew", isNum(s.skew25) ? sgn(s.skew25 * 100, 1, " pts") : "—", "put IV minus call IV · positive means puts cost more")}
      </div></div>
    </div>`;
}

// ------------------------------------------------------------------ 2b. DTE dropdown
function fillDTE(menu, selected) {
  const groups = {next: "Next expirations", weekly: "Weekly to 30 DTE", target: "45 / 60 / 90 DTE and every 30 days after"};
  let html = "";
  for (const g of Object.keys(groups)) {
    const items = menu.filter((m) => m.group === g);
    if (!items.length) continue;
    html += `<optgroup label="${groups[g]}">` + items.map((m) =>
      `<option value="${m.expiry}" ${m.expiry === selected ? "selected" : ""}>${esc(m.label)}</option>`).join("") + "</optgroup>";
  }
  $("#dte").innerHTML = html;
  $("#dte").disabled = false;
}

async function selectExpiry(expiry, keepScroll = false) {
  if (!state.symbol || !expiry) return;
  busy(true);
  try {
    const d = await api(`/api/chain/${encodeURIComponent(state.symbol)}?expiry=${expiry}&show_all=${$("#show-all").checked}`);
    setChain(d, keepScroll);
  } catch (e) { toast(e.message); }
  finally { busy(false); }
}

// ------------------------------------------------------------------ 2c. options table (classic chain)
/* To add or reorder columns, edit COLS.  `k` is a field of each contract in the /api/chain response
 * (see analysis/chain.py -> side_contracts), `f` formats it.  Calls show the list mirrored so both sides
 * read outwards from the strike column. */
const COLS = [
  {k: "bid", h: "Bid", f: (v) => fmt(v)},
  {k: "ask", h: "Ask", f: (v) => fmt(v)},
  {k: "last", h: "Last", f: (v) => fmt(v)},
  {k: "mark", h: "Mark", f: (v) => fmt(v)},
  {k: "mark_change", h: "Mark Chg", f: (v) => sgn(v)},
  {k: "volume", h: "Volume", f: int},
  {k: "oi", h: "Open Int", f: int},
  {k: "intrinsic", h: "Intrinsic", f: (v) => fmt(v)},
  {k: "delta", h: "Delta", f: (v) => fmt(v, 3)},
  {k: "iv", h: "IV", f: (v) => pct(v)},
];

function setChain(ch, keepScroll = false) {
  state.chain = ch; state.expiry = ch.expiry;
  state.byContract = {};
  for (const r of ch.rows) for (const side of ["call", "put"]) if (r[side]) state.byContract[r[side].contract] = r[side];
  if ($("#dte").value !== ch.expiry) $("#dte").value = ch.expiry;
  const st = ch.stats || {};
  const chip = (k, v, t) => `<span class="chip2"${t ? ` title="${esc(t)}"` : ""}><span>${k}</span><b>${v}</b></span>`;
  $("#chain-meta").innerHTML = [
    chip("Expiry", `${shortDate(ch.expiry)} · ${ch.dte} DTE`),
    ch.root && ch.root !== state.symbol.replace("^", "") ? chip("Root", esc(ch.root), "Yahoo lists more than one product here; showing the most traded") : "",
    chip("ATM IV", pct(st.atm_iv)),
    chip("Expected move", isNum(st.expected_move) ? `±${fmt(st.expected_move)}` : "—", "one standard deviation by expiry, from ATM IV"),
    chip("Put/Call OI", fmt(st.pc_oi)),
    chip("Strikes", `${ch.rows.length} of ${ch.total_strikes}`),
    chip("Rate", pct(ch.rate, 2), "13-week T-bill, used in Black-Scholes"),
    chip("Div yield", pct(ch.div_yield, 2)),
  ].join("");
  renderChain(ch, keepScroll);
  if (state.sub === "charts") renderChartsTab(ch);
  if (state.sel && state.byContract[state.sel.contract] && !$("#panel").hidden) openPanel(state.byContract[state.sel.contract], ch.expiry);
}

function renderChain(ch, keepScroll) {
  const wrap = $("#chain");
  const scroll = wrap.scrollTop;
  const callCols = [...COLS].reverse();
  const head = `<thead><tr class="side"><th class="calls" colspan="${COLS.length}">CALLS</th><th class="k"></th><th class="puts" colspan="${COLS.length}">PUTS</th></tr>
    <tr class="cols">${callCols.map((c) => `<th>${c.h}</th>`).join("")}<th class="k">Strike</th>${COLS.map((c) => `<th>${c.h}</th>`).join("")}</tr></thead>`;
  const cells = (x, cols, cls) => cols.map((c) => {
    if (!x) return `<td class="${cls}"></td>`;
    const sel = state.sel?.contract === x.contract ? " sel" : "";
    return `<td class="${cls}${x.itm ? " itm" : ""}${sel}" data-c="${esc(x.contract)}">${c.f(x[c.k])}</td>`;
  }).join("");
  let body = "", spotDone = false;
  for (const r of ch.rows) {
    if (!spotDone && r.strike >= ch.spot) {
      body += `<tr class="spot" id="spot-row"><td colspan="${COLS.length * 2 + 1}"><div>${esc(state.symbol.replace("^", ""))} ${fmt(ch.spot)}</div></td></tr>`;
      spotDone = true;
    }
    body += `<tr class="${r.strike === ch.atm_strike ? "atm" : ""}">${cells(r.call, callCols, "c")}<td class="k">${strikeFmt(r.strike)}</td>${cells(r.put, COLS, "p")}</tr>`;
  }
  wrap.innerHTML = `<table class="chain">${head}<tbody>${body}</tbody></table>`;
  if (keepScroll) wrap.scrollTop = scroll;
  else { const s = $("#spot-row"); if (s) wrap.scrollTop = Math.max(0, s.offsetTop - wrap.clientHeight / 2); }
}

function onChainClick(e) {
  const td = e.target.closest("td[data-c]");
  if (!td) return;
  const c = state.byContract[td.dataset.c];
  if (c) selectContract(c, state.expiry);
}

// ------------------------------------------------------------------ 2d. selected contract
function contractTitle(c, expiry, sym = state.symbol) {
  return `${sym.replace("^", "")} ${shortDate(expiry)} ${strikeFmt(c.strike)} ${c.kind === "call" ? "Call" : "Put"}`;
}

function selectContract(c, expiry, pair = null) {
  state.sel = {...c, expiry, symbol: state.symbol};
  $$("#chain td.sel").forEach((td) => td.classList.remove("sel"));
  $$(`#chain td[data-c="${CSS.escape(c.contract)}"]`).forEach((td) => td.classList.add("sel"));
  openPanel(c, expiry, pair);
}

/* `pair` = {call, put} when opened from a heatmap tile, so the panel can switch between the two */
function openPanel(c, expiry, pair = null) {
  state.sel = {...state.sel, ...c, expiry};
  const p = $("#panel");
  const sw = pair && pair.call && pair.put ? `<div class="seg side-switch">${["call", "put"].map((k) =>
    `<button class="${c.kind === k ? "on" : ""}" data-k="${k}">${k === "call" ? "Call" : "Put"}</button>`).join("")}</div>` : "";
  p.innerHTML = `
    <div class="panel-head"><div><h3>${esc(contractTitle(c, expiry).replace(/ (Call|Put)$/, ""))}
      <span class="kind-${c.kind}">${c.kind === "call" ? "Call" : "Put"}</span></h3><div class="cs">${esc(c.contract)}</div></div>
      <button class="x" title="Close (Esc)" onclick="closePanel()">✕</button></div>
    ${sw}
    <div class="tiles">
      ${tileHTML("Bid", fmt(c.bid))}${tileHTML("Ask", fmt(c.ask))}${tileHTML("Mark", fmt(c.mark))}${tileHTML("Mark Chg", sgn(c.mark_change))}
    </div>
    <div class="actions">
      <button class="primary" onclick="openAnalyze()">Analyze contract</button>
      <button class="btn" onclick="openQuote()">Quote ${esc(state.symbol.replace("^", ""))}</button>
      <button class="btn" onclick="addToWatchlist()">☆ Add to watchlist</button>
      <button class="btn" style="grid-column:1/-1" onclick="trade()">Trade</button>
    </div>`;
  if (sw) $$(".side-switch button", p).forEach((b) => b.addEventListener("click", () => selectContract(pair[b.dataset.k], expiry, pair)));
  p.hidden = false;
}

function closePanel() { $("#panel").hidden = true; }

/* TODO(DAISY): Trade is a placeholder.  When the analyzer is merged into the DAISY terminal, this should
 * open the terminal's order form pre-filled with state.sel (contract, side, mark).  Nothing is sent anywhere. */
function trade() {
  toast("Trading isn't connected yet. This button will open the order form once the analyzer is integrated into DAISY.");
}

async function addToWatchlist(sel = state.sel) {
  if (!sel) return;
  try {
    await api("/api/watchlist", {method: "POST", headers: {"Content-Type": "application/json"},
      body: JSON.stringify({contract: sel.contract, symbol: sel.symbol || state.symbol})});
    toast(`${contractTitle(sel, sel.expiry, sel.symbol || state.symbol)} added to the watchlist.`, 3500);
    updateWatchCount();
  } catch (e) { toast(e.message); }
}

// ------------------------------------------------------------------ auto refresh
async function refreshLive(force) {
  if (!state.symbol || document.hidden) return;
  if (!force && !state.summary?.market?.open) return;           // only while the market is open
  if (!force && !["analyzer", "contract"].includes(state.view)) return;
  try {
    const [s, ch] = await Promise.all([
      api(`/api/summary/${encodeURIComponent(state.symbol)}`),
      api(`/api/chain/${encodeURIComponent(state.symbol)}?expiry=${state.expiry}&show_all=${$("#show-all").checked}`),
    ]);
    state.summary = s;
    renderSummary($("#summary"), s);
    setChain(ch, true);
    checkFreshness(s);
    if (force) { state.heat = null; loadHeatmap(); }
  } catch (e) { if (force) toast(e.message); }
}

// ------------------------------------------------------------------ watchlist
async function updateWatchCount() {
  try {
    const d = await api("/api/watchlist");
    $("#wl-count").textContent = d.items.length; $("#wl-count").hidden = !d.items.length;
    return d;
  } catch { return null; }
}

async function loadWatchlist() {
  $("#wl-table").innerHTML = '<p class="muted">Loading…</p>';
  const d = await updateWatchCount();
  if (!d) { $("#wl-table").innerHTML = '<p class="muted">Couldn’t load the watchlist.</p>'; return; }
  if (!d.items.length) { $("#wl-table").innerHTML = '<p class="muted">No contracts yet. Select a contract in the chain and press “Add to watchlist”.</p>'; return; }
  $("#wl-table").innerHTML = `<table><thead><tr><th>Contract</th><th>Underlying</th><th class="n">Expiry</th><th class="n">DTE</th>
    <th class="n">Added at</th><th class="n">Bid</th><th class="n">Ask</th><th class="n">Mark</th><th class="n">Since added</th>
    <th class="n">Delta</th><th class="n">IV</th><th></th></tr></thead><tbody>${d.items.map((i) => `
    <tr class="${i.expired ? "expired" : ""}">
      <td class="t"><b>${esc(contractTitle(i, i.expiry, i.symbol))}</b><div class="meta">${esc(i.contract)}</div></td>
      <td class="t">${esc(i.symbol)} ${i.live ? `<span class="muted">${fmt(i.live.spot)}</span>` : ""}</td>
      <td class="n">${shortDate(i.expiry)}</td><td class="n">${i.expired ? "expired" : i.dte}</td>
      <td class="n">${fmt(i.added_mark)}</td><td class="n">${fmt(i.live?.bid)}</td><td class="n">${fmt(i.live?.ask)}</td>
      <td class="n">${fmt(i.mark)}</td><td class="n">${sgn(i.change_since_added)}</td>
      <td class="n">${fmt(i.live?.delta, 3)}</td><td class="n">${pct(i.live?.iv)}</td>
      <td class="n" style="white-space:nowrap">${i.expired ? "" : `<button class="btn small" onclick='analyzeFromWatch(${JSON.stringify(i.contract)}, ${JSON.stringify(i.symbol)})'>Analyze</button>`}
        <button class="x" title="Remove" onclick="removeWatch(${i.id})">✕</button></td>
    </tr>`).join("")}</tbody></table>`;
}

async function removeWatch(id) {
  try { await api(`/api/watchlist/${id}`, {method: "DELETE"}); loadWatchlist(); } catch (e) { toast(e.message); }
}

async function analyzeFromWatch(contract, symbol) {
  state.sel = {contract, symbol};
  if (state.symbol !== symbol) {
    $("#sym").value = symbol.replace("^", "");
    await loadTicker(symbol.replace("^", ""));
  }
  state.sel = {contract, symbol};
  openAnalyze(contract, symbol);
}

document.addEventListener("DOMContentLoaded", init);
