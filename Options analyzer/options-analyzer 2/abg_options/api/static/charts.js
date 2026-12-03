/* DAISY Options Analyzer - SVG charts (strike on the x-axis) and the heatmap.
 *
 * The terminal's chart library (Lightweight Charts) only draws TIME on the x-axis, so the strike-based
 * charts are drawn here as plain SVG by svgChart().  Candlesticks still use Lightweight Charts (contract.js).
 *
 * svgChart(el, {
 *   height, xFmt, yFmt,                     axis label formatters
 *   series: [{type: "bars"|"line"|"area", data: [[x, y], ...], color, offset, dash, label}],
 *   vlines: [{x, label, color, dash}],      vertical markers (spot price, breakeven...)
 *   hline: 0,                               horizontal reference line (e.g. zero P&L)
 *   tooltip: (x) => html                    hover text for the x under the mouse
 * })
 */
"use strict";

function niceTicks(lo, hi, n = 5) {
  if (!(hi > lo)) { hi = lo + 1; }
  const raw = (hi - lo) / n, mag = 10 ** Math.floor(Math.log10(raw));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((s) => raw <= s) || 10 * mag;
  const out = [];
  for (let v = Math.ceil(lo / step) * step; v <= hi + step * 1e-9; v += step) out.push(+v.toFixed(10));
  return out;
}

function svgChart(el, o) {
  el._chart = o;
  const draw = () => {
    const W = Math.max(el.clientWidth, 260), H = o.height || 240;
    const m = {l: 54, r: 12, t: 10, b: 26};
    const all = o.series.flatMap((s) => s.data.filter((p) => isNum(p[1])));
    if (!all.length) { el.innerHTML = '<p class="muted">No data for this expiry.</p>'; return; }
    let x0 = o.xMin ?? Math.min(...all.map((p) => p[0])), x1 = o.xMax ?? Math.max(...all.map((p) => p[0]));
    const bars = o.series.filter((s) => s.type === "bars");
    const xs = [...new Set(all.map((p) => p[0]))].sort((a, b) => a - b);
    const minGap = xs.length > 1 ? Math.min(...xs.slice(1).map((v, i) => v - xs[i])) : 1;
    if (bars.length) { x0 -= minGap / 2; x1 += minGap / 2; }
    let y0 = Math.min(o.yMin ?? 0, ...all.map((p) => p[1])), y1 = Math.max(...all.map((p) => p[1]));
    if (o.hline !== undefined) { y0 = Math.min(y0, o.hline); y1 = Math.max(y1, o.hline); }
    const pad = (y1 - y0) * 0.06 || 1; y1 += pad; if (y0 < 0) y0 -= pad;
    const X = (v) => m.l + (v - x0) / (x1 - x0 || 1) * (W - m.l - m.r);
    const Y = (v) => H - m.b - (v - y0) / (y1 - y0 || 1) * (H - m.t - m.b);
    const grid = css("--grid"), muted = css("--text-muted");
    let s = `<svg viewBox="0 0 ${W} ${H}" height="${H}" role="img">`;
    for (const t of niceTicks(y0, y1, 4)) {
      s += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(t)}" y2="${Y(t)}" stroke="${grid}"/>` +
        `<text x="${m.l - 6}" y="${Y(t) + 3}" text-anchor="end">${(o.yFmt || fmt)(t)}</text>`;
    }
    for (const t of niceTicks(x0, x1, Math.max(3, Math.floor(W / 90)))) {
      if (t < x0 || t > x1) continue;
      s += `<text x="${X(t)}" y="${H - 8}" text-anchor="middle">${(o.xFmt || fmt)(t)}</text>`;
    }
    if (o.hline !== undefined) s += `<line x1="${m.l}" x2="${W - m.r}" y1="${Y(o.hline)}" y2="${Y(o.hline)}" stroke="${muted}" stroke-width="1"/>`;
    const bw = bars.length ? Math.max(1, (X(x0 + minGap) - X(x0)) * 0.8 / bars.length) : 0;
    for (const se of o.series) {
      const pts = se.data.filter((p) => isNum(p[1]));
      if (se.type === "bars") {
        const off = (se.offset || 0) * bw;
        for (const [x, y] of pts) {
          const top = Y(Math.max(y, 0)), bot = Y(Math.min(y, 0));
          s += `<rect x="${X(x) - bw * bars.length / 2 + off}" y="${top}" width="${bw}" height="${Math.max(bot - top, 0.5)}" fill="${se.color}" rx="1"/>`;
        }
      } else {
        const d = pts.map((p, i) => `${i ? "L" : "M"}${X(p[0]).toFixed(1)},${Y(p[1]).toFixed(1)}`).join("");
        if (se.type === "area" && pts.length) {
          s += `<path d="${d}L${X(pts.at(-1)[0])},${Y(Math.max(y0, 0))}L${X(pts[0][0])},${Y(Math.max(y0, 0))}Z" fill="${se.color}" opacity=".18"/>`;
        }
        s += `<path d="${d}" fill="none" stroke="${se.color}" stroke-width="${se.width || 2}" ${se.dash ? `stroke-dasharray="${se.dash}"` : ""}/>`;
        if (se.dots) for (const [x, y] of pts) s += `<circle cx="${X(x)}" cy="${Y(y)}" r="2.2" fill="${se.color}"/>`;
      }
    }
    for (const v of o.vlines || []) {
      if (!isNum(v.x) || v.x < x0 || v.x > x1) continue;
      s += `<line x1="${X(v.x)}" x2="${X(v.x)}" y1="${m.t}" y2="${H - m.b}" stroke="${v.color || muted}" stroke-dasharray="${v.dash || "4 3"}"/>` +
        (v.label ? `<text x="${X(v.x) + 4}" y="${m.t + 10 + (v.row || 0) * 12}" style="fill:${v.color || muted}">${esc(v.label)}</text>` : "");
    }
    s += `<line class="guide" x1="0" x2="0" y1="${m.t}" y2="${H - m.b}" stroke="${muted}" visibility="hidden"/></svg><div class="tip" hidden></div>`;
    el.innerHTML = s;
    const svg = el.querySelector("svg"), tipEl = el.querySelector(".tip"), guide = el.querySelector(".guide");
    svg.addEventListener("mousemove", (ev) => {
      const r = svg.getBoundingClientRect();
      const px = (ev.clientX - r.left) * (W / r.width);
      if (px < m.l || px > W - m.r || !o.tooltip) { tipEl.hidden = true; guide.setAttribute("visibility", "hidden"); return; }
      let xv = x0 + (px - m.l) / (W - m.l - m.r) * (x1 - x0);
      if (o.snap !== false && xs.length) xv = xs.reduce((a, b) => Math.abs(b - xv) < Math.abs(a - xv) ? b : a);
      const html = o.tooltip(xv);
      if (!html) { tipEl.hidden = true; return; }
      guide.setAttribute("x1", X(xv)); guide.setAttribute("x2", X(xv)); guide.setAttribute("visibility", "visible");
      tipEl.innerHTML = html; tipEl.hidden = false;
      const left = (X(xv) / W) * r.width;
      tipEl.style.left = (left > r.width / 2 ? left - tipEl.offsetWidth - 10 : left + 10) + "px";
      tipEl.style.top = "8px";
    });
    svg.addEventListener("mouseleave", () => { tipEl.hidden = true; guide.setAttribute("visibility", "hidden"); });
  };
  draw();
  if (!el._ro) { el._ro = new ResizeObserver(() => el._chart && el._lastW !== el.clientWidth && (el._lastW = el.clientWidth, el._redraw())); el._ro.observe(el); }
  el._redraw = draw; el._lastW = el.clientWidth;
}

const legend = (items) => items.map(([label, color, dash]) =>
  `<span><span class="sw" style="background:${dash ? "none" : color};${dash ? `border-top:2px dashed ${color};height:0` : ""}"></span>${esc(label)}</span>`).join("");

// ------------------------------------------------------------------ 4. options charts for the selected DTE
function renderChartsTab(ch) {
  const c = ch.charts, st = ch.stats || {}, dist = ch.distribution || {};
  const callC = css("--call"), putC = css("--put"), accent = css("--accent");
  const spotLine = {x: ch.spot, label: `spot ${fmt(ch.spot)}`, color: accent};
  $("#chart-stats").innerHTML = [
    tileHTML("Put / Call OI", fmt(st.pc_oi), "above 1 means more puts are open than calls"),
    tileHTML("Put / Call volume", fmt(st.pc_volume), "same ratio for contracts traded today"),
    tileHTML("Max pain", isNum(st.max_pain) ? strikeFmt(st.max_pain) : "—", "strike where option buyers would collect the least"),
    tileHTML("ATM IV", pct(st.atm_iv), "implied volatility at the current price"),
    tileHTML("Expected move", isNum(st.expected_move) ? `±${fmt(st.expected_move)}` : "—", "one standard deviation by expiry"),
    tileHTML("ATM straddle", fmt(st.straddle), "cost of the at-the-money call plus put"),
    tileHTML("25Δ skew", isNum(ch.skew?.skew) ? sgn(ch.skew.skew * 100, 1, " pts") : "—", "put IV minus call IV at 25 delta"),
    tileHTML("Call / Put OI", `${big(st.call_oi)} / ${big(st.put_oi)}`),
  ].join("");

  const pair = (a) => c.strikes.map((k, i) => [k, a[i]]);
  const tipPair = (label, a, b) => (x) => { const i = c.strikes.indexOf(x); return i < 0 ? "" :
    `<b>Strike ${strikeFmt(x)}</b><br><span style="color:${callC}">Calls</span> ${label(a[i])}<br><span style="color:${putC}">Puts</span> ${label(b[i])}`; };
  $("#lg-oi").innerHTML = legend([["Calls", callC], ["Puts", putC]]);
  svgChart($("#ch-oi"), {series: [{type: "bars", data: pair(c.call_oi), color: callC, offset: 0}, {type: "bars", data: pair(c.put_oi), color: putC, offset: 1}],
    vlines: [spotLine, ...(isNum(st.max_pain) ? [{x: st.max_pain, label: "max pain", row: 1}] : [])],
    xFmt: strikeFmt, yFmt: big, tooltip: tipPair(int, c.call_oi, c.put_oi)});
  $("#lg-vol").innerHTML = legend([["Calls", callC], ["Puts", putC]]);
  svgChart($("#ch-vol"), {series: [{type: "bars", data: pair(c.call_volume), color: callC, offset: 0}, {type: "bars", data: pair(c.put_volume), color: putC, offset: 1}],
    vlines: [spotLine], xFmt: strikeFmt, yFmt: big, tooltip: tipPair(int, c.call_volume, c.put_volume)});
  $("#lg-skew").innerHTML = legend([["Call IV", callC], ["Put IV", putC]]);
  svgChart($("#ch-skew"), {series: [{type: "line", data: pair(c.call_iv), color: callC, dots: true}, {type: "line", data: pair(c.put_iv), color: putC, dots: true}],
    vlines: [spotLine], xFmt: strikeFmt, yFmt: (v) => fmt(v * 100, 0) + "%", yMin: Infinity, tooltip: tipPair((v) => pct(v), c.call_iv, c.put_iv)});

  const xs = dist.x || [];
  const series = [];
  if (dist.market?.length) series.push({type: "area", data: xs.map((x, i) => [x, dist.market[i]]), color: accent});
  if (dist.lognormal?.length) series.push({type: "line", data: xs.map((x, i) => [x, dist.lognormal[i]]), color: css("--text-secondary"), dash: "5 4", width: 1.5});
  $("#lg-dist").innerHTML = legend([...(dist.market?.length ? [["Market-implied", accent]] : []), ["Lognormal (ATM IV)", css("--text-secondary"), true]]);
  const sd = dist.stats || {};
  svgChart($("#ch-dist"), {series, snap: false, xFmt: strikeFmt, yFmt: () => "",   // density values have no intuitive unit
    vlines: [spotLine, ...(isNum(sd.p16) ? [{x: sd.p16, label: "-1σ", row: 1}, {x: sd.p84, label: "+1σ", row: 1}] : [])],
    tooltip: (x) => {
      if (!xs.length) return "";
      const i = xs.reduce((b, v, j) => Math.abs(v - x) < Math.abs(xs[b] - x) ? j : b, 0);
      const below = (arr) => { if (!arr?.length) return null; let a = 0, tot = 0;
        for (let j = 1; j < xs.length; j++) { const s = (arr[j] + arr[j - 1]) / 2 * (xs[j] - xs[j - 1]); tot += s; if (j <= i) a += s; } return a / tot; };
      const pm = below(dist.market), pl = below(dist.lognormal);
      return `<b>Price ${fmt(xs[i])} at expiry</b>` + (pm !== null ? `<br>chance below · market ${pct(pm)}` : "") + (pl !== null ? `<br>chance below · lognormal ${pct(pl)}` : "");
    }});
  $("#dist-foot").textContent = dist.method === "breeden-litzenberger"
    ? `where option prices say the stock is likely to finish by expiry · middle ${fmt(sd.median)}, 1σ range ${fmt(sd.p16)} – ${fmt(sd.p84)}, ` +
      `${pct(sd.prob_below_spot)} chance of finishing below today's price`
    : "not enough liquid strikes for the market curve, so only the lognormal estimate is shown";
}

// ------------------------------------------------------------------ 3. contract heatmap
/* Each tile compares the CALL and the PUT at one strike and expiry for the chosen metric:
 *   greener = calls dominate, redder = puts dominate, paler = little in it (or close to even).
 * `dom` returns a score from -1 (all puts) to +1 (all calls); `weight` (0..1) fades thin tiles. */
async function loadHeatmap() {
  if (!state.symbol) return;
  const sym = state.symbol;
  $("#heat").innerHTML = '<p class="muted pad">Loading every expiry in the list…</p>';
  try {
    const d = await api(`/api/heatmap/${encodeURIComponent(sym)}`);
    if (sym !== state.symbol) return;                    // user moved on to another ticker
    state.heat = d;
    if (state.sub === "heatmap") renderHeatmap();
  } catch (e) { $("#heat").innerHTML = `<p class="muted pad">Heatmap unavailable: ${esc(e.message)}</p>`; }
}

const share = (a, b) => (isNum(a) || isNum(b)) && (Math.abs(+a || 0) + Math.abs(+b || 0)) > 0
  ? ((Math.abs(+a || 0) - Math.abs(+b || 0)) / (Math.abs(+a || 0) + Math.abs(+b || 0))) : null;
const HEAT = {
  oi: {name: "open interest", f: big, dom: share, total: true,
       fn: "which side has more contracts open at each strike"},
  v:  {name: "volume", f: big, dom: share, total: true, fn: "which side traded more contracts today"},
  iv: {name: "implied volatility", f: (v) => pct(v, 0), dom: (c, p) => isNum(c) && isNum(p) ? Math.max(-1, Math.min(1, (c - p) / ((c + p) / 2) * 4)) : null,
       fn: "which side is priced with higher volatility"},
  m:  {name: "mark", f: (v) => fmt(v), dom: share, fn: "which side costs more"},
  mc: {name: "mark change", f: (v) => isNum(v) ? (v > 0 ? "+" : "") + fmt(v) : "—",
       dom: (c, p) => isNum(c) && isNum(p) && (Math.abs(c) + Math.abs(p)) > 0 ? (c - p) / (Math.abs(c) + Math.abs(p)) : null,
       fn: "which side gained more since the last close"},
  d:  {name: "delta", f: (v) => fmt(v, 2), dom: share, fn: "which side is more in the money (bigger delta)"},
};

function renderHeatmap() {
  const d = state.heat;
  if (!d) return;
  const metric = state.heatMetric, H = HEAT[metric];
  const callC = css("--call"), putC = css("--put"), surf = css("--surface-2");
  let maxTot = 1e-9;
  if (H.total) d.grid.call.forEach((row, i) => row.forEach((c, j) => {
    const p = d.grid.put[i][j]; maxTot = Math.max(maxTot, (+c?.[metric] || 0) + (+p?.[metric] || 0)); }));
  const spotK = d.strikes.reduce((a, b) => Math.abs(b - d.spot) < Math.abs(a - d.spot) ? b : a, d.strikes[0]);
  const cellHTML = (c, p, i, j) => {
    if (!c && !p) return '<td class="empty">·</td>';
    const cv = c?.[metric], pv = p?.[metric];
    const s = H.dom(cv, pv);
    const w = H.total ? Math.sqrt(((+cv || 0) + (+pv || 0)) / maxTot) : 1;
    const strength = s === null ? 0 : Math.min(1, Math.abs(s) * 0.75 + 0.25) * (0.35 + 0.65 * w);
    const bg = s === null ? surf : `color-mix(in srgb, ${s >= 0 ? callC : putC} ${(strength * 78).toFixed(0)}%, ${surf})`;
    const fg = strength > 0.55 ? "color:#fff" : "";
    const main = H.total ? H.f((+cv || 0) + (+pv || 0)) : `${H.f(cv)}`;
    const sub = H.total ? (s === null ? "" : `${Math.round((s + 1) * 50)}% calls`) : `put ${H.f(pv)}`;
    const title = `${shortDate(d.expiries[j].expiry)} ${strikeFmt(d.strikes[i])}\nCall ${H.f(cv)} · Put ${H.f(pv)}`;
    return `<td class="hm" style="background:${bg};${fg}" data-r="${i}" data-j="${j}" title="${esc(title)}">
      <span class="tv">${H.total ? main : "call " + main}</span><span class="ts">${sub}</span></td>`;
  };
  const rows = d.strikes.map((k, i) => i).reverse();
  $("#heat").innerHTML = `<table class="heat"><thead><tr><th class="k">Strike</th>${d.expiries.map((e, j) =>
    `<th>${shortDate(e.expiry)}<small>${e.dte} DTE${d.loaded[j] ? "" : " · n/a"}</small></th>`).join("")}</tr></thead><tbody>${rows.map((i) =>
    `<tr class="${d.strikes[i] === spotK ? "spotrow" : ""}"><td class="k">${strikeFmt(d.strikes[i])}</td>${d.expiries.map((_, j) =>
      cellHTML(d.grid.call[i][j], d.grid.put[i][j], i, j)).join("")}</tr>`).join("")}</tbody></table>`;
  $("#heat-scale").innerHTML = `<span>puts dominate</span><i style="background:linear-gradient(90deg, ${putC}, ${surf}, ${callC})"></i><span>calls dominate</span>`;
  $("#heat-fn").textContent = H.fn + " · highlighted strike is nearest the current price · click a tile to open its call or put";
  const sr = $("#heat tr.spotrow");
  if (sr) $("#heat").scrollTop = Math.max(0, sr.offsetTop - $("#heat").clientHeight / 2);
}

document.addEventListener("DOMContentLoaded", () => {
  $("#heat-metric").addEventListener("change", (e) => { state.heatMetric = e.target.value; renderHeatmap(); });
  // 3a. selecting a tile opens the same contract panel as selecting a chain row (dominant side first)
  $("#heat").addEventListener("click", (e) => {
    const td = e.target.closest("td[data-j]");
    if (!td || !state.heat) return;
    const d = state.heat, i = +td.dataset.r, j = +td.dataset.j, exp = d.expiries[j].expiry;
    const toContract = (cell, kind) => cell && {contract: cell.c, kind, strike: d.strikes[i], bid: cell.b, ask: cell.a, mark: cell.m, mark_change: cell.mc};
    const pair = {call: toContract(d.grid.call[i][j], "call"), put: toContract(d.grid.put[i][j], "put")};
    const s = HEAT[state.heatMetric].dom(d.grid.call[i][j]?.[state.heatMetric], d.grid.put[i][j]?.[state.heatMetric]);
    const first = (s !== null && s < 0 && pair.put) || !pair.call ? pair.put : pair.call;
    selectContract(first, exp, pair);
  });
});
