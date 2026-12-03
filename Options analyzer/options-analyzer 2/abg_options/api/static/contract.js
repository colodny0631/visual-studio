/* DAISY Options Analyzer - "Analyze contract" view and "Quote" view.
 *
 * Analyze contract (from the panel, a heatmap tile or the watchlist) loads /api/contract/{symbol} and shows:
 *   1. the contract's price chart with tools (intervals, ranges, zoom, moving averages, underlying overlay,
 *      log scale, drawn levels) and the P&L chart (long/short, quantity, entry price)
 *   2. probabilities, contract summary, Greeks, IV & realized volatility
 *   3. the timeline: earnings, dividends and macro dates before expiry, with Black-Scholes caveats
 */
"use strict";
const CT = {data: null, side: "long", qty: 1, entry: null, interval: "1d", chart: null, series: {},
            tools: {sma: false, ema: false, volume: true, under: false, log: false, mark: true}, levels: [], drawing: false};

function chartOpts(height, intraday) {
  return {
    height, autoSize: true,
    layout: {background: {type: "solid", color: css("--surface-1")}, textColor: css("--text-secondary"), fontSize: 11},
    grid: {vertLines: {color: css("--grid")}, horzLines: {color: css("--grid")}},
    rightPriceScale: {borderVisible: false}, leftPriceScale: {borderVisible: false, visible: false},
    timeScale: {borderVisible: false, timeVisible: !!intraday, rightOffset: 4},
    crosshair: {mode: 0},
    handleScroll: true, handleScale: true,          // drag to pan, wheel / pinch to zoom, drag the axes to stretch
  };
}

/* simple candle chart (used by the Quote view) */
function candleChart(el, candles, intraday, height = 340) {
  el.innerHTML = "";
  if (!window.LightweightCharts || !candles.length) {
    el.innerHTML = `<p class="muted pad">${candles.length ? "Chart library missing" : "No price history from Yahoo for this yet"}</p>`;
    el.style.height = "auto";
    return null;
  }
  el.style.height = height + "px";
  const chart = LightweightCharts.createChart(el, chartOpts(height, intraday));
  const up = css("--up"), down = css("--down");
  chart.addCandlestickSeries({upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false})
    .setData(candles.map(({time, open, high, low, close}) => ({time, open, high, low, close})));
  const vol = chart.addHistogramSeries({priceScaleId: "vol", priceFormat: {type: "volume"}, lastValueVisible: false, priceLineVisible: false});
  chart.priceScale("vol").applyOptions({scaleMargins: {top: 0.8, bottom: 0}});
  vol.setData(candles.map((c) => ({time: c.time, value: c.volume, color: (c.close >= c.open ? up : down) + "66"})));
  chart.timeScale().fitContent();
  return chart;
}

// ------------------------------------------------------------------ Analyze contract
async function openAnalyze(contract = state.sel?.contract, symbol = state.sel?.symbol || state.symbol) {
  if (!contract) return;
  closePanel();
  showView("contract");
  $("#ct-title").textContent = "Loading…"; $("#ct-sub").textContent = "";
  $("#ct-body").innerHTML = "";
  busy(true);
  try {
    const d = await api(`/api/contract/${encodeURIComponent(contract)}?symbol=${encodeURIComponent(symbol)}`);
    Object.assign(CT, {data: d, entry: d.contract.mark, qty: 1, side: "long", interval: "1d", levels: [], drawing: false});
    state.sel = {...d.contract, expiry: d.expiry, symbol: d.symbol};
    renderAnalyze();
  } catch (e) {
    $("#ct-title").textContent = "Couldn't analyze " + contract;
    $("#ct-body").innerHTML = `<div class="card"><p>${esc(e.message)}</p></div>`;
  } finally { busy(false); }
}

const block = (label, value, sub = "", fn = "", extra = "", cls = "") =>
  `<div class="block ${cls}"><span>${label}</span><b>${value}</b>${sub ? `<em>${sub}</em>` : ""}${extra}${fn ? `<div class="fn">${fn}</div>` : ""}</div>`;
const meterHTML = (v, color = "") => `<div class="meter"><i style="width:${isNum(v) ? Math.min(100, Math.max(0, v * 100)).toFixed(1) : 0}%;${color ? `background:${color}` : ""}"></i></div>`;

function renderAnalyze() {
  const d = CT.data, c = d.contract, s = d.summary, p = d.probabilities || {}, iv = d.iv_summary, det = d.details, rv = d.realized;
  const kindTxt = c.kind === "call" ? "Call" : "Put";
  $("#ct-title").innerHTML = `${esc(d.symbol.replace("^", ""))} ${strikeFmt(c.strike)} <span class="kind-${c.kind}">${kindTxt}</span> · ${shortDate(d.expiry)}`;
  $("#ct-sub").textContent = `${c.contract} · ${d.dte} days to expiry · ${s.exercise} · underlying ${fmt(d.spot)}`;
  const callOrPut = c.kind === "call" ? css("--call") : css("--put");

  // ---------------- volatility bars (contract IV vs realized vol)
  const vols = [["Contract IV", iv.contract_iv, "iv"], ["Realized 10 day", rv.rv10], ["Realized 20 day", rv.rv20], ["Realized 30 day", rv.rv30], ["Realized 60 day", rv.rv60]];
  const vmax = Math.max(...vols.map((v) => +v[1] || 0), 0.01);
  const volBars = vols.map(([l, v, cls]) => `<div class="vol-bar ${cls || ""}"><span>${l}</span>
    <div class="track"><i style="width:${isNum(v) ? (v / vmax * 100).toFixed(1) : 0}%"></i></div><b>${pct(v)}</b></div>`).join("");

  $("#ct-body").innerHTML = `
    <section class="card">
      <div class="card-head"><h2>Contract price</h2><span class="fn" id="ct-int-note"></span></div>
      <div class="chart-tools" id="ct-tools">
        <div class="seg" id="ct-int"><button data-i="1d" class="on">Daily</button><button data-i="1w">Weekly</button>
          <button data-i="1h">Hourly</button><button data-i="15m">15 min</button></div>
        <div class="seg" id="ct-range"><button data-r="5">1W</button><button data-r="21">1M</button><button data-r="63">3M</button>
          <button data-r="126">6M</button><button data-r="0" class="on">All</button></div>
        <span class="sep"></span>
        <button class="tool" data-z="in" title="Zoom in">＋</button><button class="tool" data-z="out" title="Zoom out">－</button>
        <button class="tool" data-z="fit" title="Fit all data">Fit</button>
        <span class="sep"></span>
        <button class="tool" data-t="sma" title="20-period simple moving average">SMA 20</button>
        <button class="tool" data-t="ema" title="9-period exponential moving average">EMA 9</button>
        <button class="tool on" data-t="volume">Volume</button>
        <button class="tool on" data-t="mark" title="Current mark as a dashed line">Mark line</button>
        <button class="tool" data-t="under" title="Underlying close on the left axis">Underlying</button>
        <button class="tool" data-t="log" title="Logarithmic price scale">Log</button>
        <span class="sep"></span>
        <button class="tool" id="ct-draw" title="Click the chart to place a horizontal level">✎ Draw level</button>
        <button class="tool" id="ct-clear">Clear levels</button>
      </div>
      <div class="chart-box"><div class="ohlc" id="ct-ohlc"></div><div id="ct-price" class="chart price"></div></div>
      <div class="fn">drag to pan · scroll or pinch to zoom · drag the price axis to stretch it</div>
    </section>

    <div class="ct-grid">
      <section class="card"><div class="card-head"><h2>Profit &amp; loss</h2><div class="legend" id="lg-pnl"></div></div>
        <div class="pnl-controls">
          <div class="seg" id="pnl-side"><button data-s="long" class="on">Long</button><button data-s="short">Short</button></div>
          <label>Contracts <input type="number" id="pnl-qty" min="1" step="1" value="1"></label>
          <label>Entry price <input type="number" id="pnl-entry" min="0" step="0.01" value="${isNum(c.mark) ? c.mark.toFixed(2) : ""}"></label>
        </div>
        <div id="ch-pnl" class="svgchart"></div>
        <div class="fn">profit at each stock price · solid at expiry, orange today, dashed halfway to expiry</div>
        <div class="pnl-read" id="pnl-read"></div></section>

      <section class="card"><h2>Probabilities</h2>
        ${isNum(p.itm) ? `
        <div class="prob-ring">
          <div class="ring" style="background:conic-gradient(${callOrPut} ${(p.itm * 360).toFixed(1)}deg, var(--surface-2) 0)"><b>${pct(p.itm, 0)}</b></div>
          <div><div class="group-title" style="margin:0 0 4px">Finish in the money</div>
            <div class="fn">chance this ${kindTxt.toLowerCase()} is worth something at expiry</div></div>
        </div>
        <div class="blocks two" style="margin-top:14px">
          ${block("Profit if long", pct(p.profit_long), "", "chance the stock passes breakeven by expiry", meterHTML(p.profit_long))}
          ${block("Profit if short", pct(p.profit_short), "", "chance a seller keeps money at expiry", meterHTML(p.profit_short))}
          ${block("Touch strike", c.itm ? "already ITM" : "≈ " + pct(p.touch), "", "rough chance of reaching the strike before expiry")}
          ${block("Expected move", `±${fmt(p.expected_move)}`, `${fmt(d.spot - p.expected_move)} – ${fmt(d.spot + p.expected_move)}`, "one standard deviation by expiry")}
        </div>
        <div class="fn" style="margin-top:10px">Black-Scholes at this contract's IV, ignoring early exercise · Monte Carlo can be added later</div>`
        : '<p class="muted">No implied volatility for this contract, so no probabilities</p>'}
      </section>
    </div>

    <div class="ct-grid" style="grid-template-columns:1fr 1fr">
      <section class="card"><h2>Contract summary</h2>
        <div class="sub-title">Pricing</div>
        <div class="blocks">
          ${block("Bid", fmt(c.bid))}${block("Ask", fmt(c.ask))}${block("Mark", fmt(c.mark), "", "midpoint of bid and ask", "", "hl")}
          ${block("Last trade", fmt(c.last))}
          ${block("Spread", fmt(det.spread), isNum(det.spread_pct) ? `${fmt(det.spread_pct, 1)}% of mark` : "", "ask minus bid · tighter is cheaper to trade")}
          ${block("Cost per contract", "$" + fmt(det.premium_per_contract), "", "mark × 100 shares")}
        </div>
        <div class="sub-title">Value</div>
        <div class="blocks">
          ${block("Intrinsic", fmt(c.intrinsic), "", "what it's worth if exercised now")}
          ${block("Time value", fmt(c.extrinsic), "", "the part that decays to zero by expiry")}
          ${block("Breakeven", fmt(det.breakeven), "", "stock price needed at expiry to break even")}
          ${block("Moneyness", isNum(det.moneyness) ? `${fmt(Math.abs(det.moneyness), 1)}%` : "—", c.itm ? "in the money" : "out of the money", "distance between the stock and the strike")}
          ${block("Strike", strikeFmt(c.strike))}${block("Expiry", shortDate(d.expiry), `${d.dte} days`)}
        </div>
        <div class="sub-title">Activity</div>
        <div class="blocks">
          ${block("Volume", int(c.volume), "", "contracts traded in the latest session")}
          ${block("Open interest", int(c.oi), "", "contracts still open")}
          ${block("Mark change", sgn(c.mark_change), "", c.mark_change_src === "mark" ? "vs last closing mark" : "change in last trade price")}
        </div>
      </section>

      <section class="card"><h2>Greeks</h2>
        <div class="blocks two">
          ${block("Delta", fmt(c.delta, 3), `$${fmt(c.delta * d.multiplier, 1)} per contract`, "option price change for a $1 stock move", meterHTML(Math.abs(c.delta), callOrPut), "hl")}
          ${block("Gamma", fmt(c.gamma, 4), `${fmt(c.gamma * d.multiplier, 2)} delta per contract`, "how fast delta changes for a $1 move")}
          ${block("Theta", fmt(c.theta, 3), `$${fmt(c.theta * d.multiplier)} per contract`, "value lost per day from time passing")}
          ${block("Vega", fmt(c.vega, 3), `$${fmt(c.vega * d.multiplier)} per contract`, "value change if IV rises 1 point")}
          ${block("Rho", fmt(c.rho, 3), `$${fmt(c.rho * d.multiplier)} per contract`, "value change if rates rise 1%")}
          ${block("Inputs", pct(c.iv), `rate ${pct(d.rate, 2)} · yield ${pct(d.div_yield, 2)}`, "Black-Scholes IV and inputs used for every Greek")}
        </div>
      </section>
    </div>

    <section class="card"><h2>Implied &amp; realized volatility</h2>
      <div class="ct-grid" style="grid-template-columns:1.2fr 1fr;margin:0">
        <div class="blocks">
          ${block("Contract IV", pct(iv.contract_iv) + (iv.iv_src === "yahoo" ? " <small>(Yahoo)</small>" : ""), "", "volatility priced into this contract", "", "hl")}
          ${block("ATM IV, this expiry", pct(iv.atm_iv_expiry), "", "at-the-money IV for the same date")}
          ${block("ATM IV, ~30 days", pct(iv.atm_iv_30d), "", "the summary's headline IV")}
          ${block("IV Rank", fmt(iv.iv_rank, 0), "", s.iv_history_days >= 20 ? "where IV sits in its 1-year range" : "vs 1-year realized vol until IV history builds", meterHTML(isNum(iv.iv_rank) ? iv.iv_rank / 100 : null))}
          ${block("IV − RV30", isNum(iv.iv_minus_rv30) ? sgn(iv.iv_minus_rv30 * 100, 1, " pts") : "—", "", "positive means options price in more movement than the stock has shown")}
        </div>
        <div><div class="vol-bars">${volBars}</div>
          <div class="fn" style="margin-top:10px">realized vol is how much the stock actually moved, annualized · compare it with what the contract is pricing</div></div>
      </div>
    </section>

    <section class="card"><div class="card-head"><h2>Timeline to expiry</h2>
      <div class="legend">${[["earnings", "Earnings"], ["dividend", "Ex-dividend"], ["macro", "Macro"], ["expiry", "Expiry"]].map(([k, l]) =>
        `<span><span class="dot ${k}"></span> ${l}</span>`).join("")}</div></div>
      <div class="fn" style="margin:-4px 0 10px">dates the Black-Scholes numbers don't account for</div>
      <div id="ct-timeline"></div></section>`;

  // ---------------- wire up the controls
  $$("#ct-int button").forEach((b) => b.addEventListener("click", () => {
    CT.interval = b.dataset.i; $$("#ct-int button").forEach((x) => x.classList.toggle("on", x === b)); drawPrice();
  }));
  $$("#ct-range button").forEach((b) => b.addEventListener("click", () => {
    $$("#ct-range button").forEach((x) => x.classList.toggle("on", x === b)); setRange(+b.dataset.r);
  }));
  $$("#ct-tools [data-z]").forEach((b) => b.addEventListener("click", () => zoom(b.dataset.z)));
  $$("#ct-tools [data-t]").forEach((b) => b.addEventListener("click", () => {
    CT.tools[b.dataset.t] = !CT.tools[b.dataset.t]; b.classList.toggle("on", CT.tools[b.dataset.t]); drawPrice(true);
  }));
  $("#ct-draw").addEventListener("click", () => {
    CT.drawing = !CT.drawing; $("#ct-draw").classList.toggle("on", CT.drawing); $("#ct-price").classList.toggle("drawing", CT.drawing);
  });
  $("#ct-clear").addEventListener("click", () => { CT.levels = []; drawPrice(true); });
  $$("#pnl-side button").forEach((b) => b.addEventListener("click", () => {
    CT.side = b.dataset.s; $$("#pnl-side button").forEach((x) => x.classList.toggle("on", x === b)); drawPnl();
  }));
  $("#pnl-qty").addEventListener("input", (e) => { CT.qty = Math.max(1, +e.target.value || 1); drawPnl(); });
  $("#pnl-entry").addEventListener("input", (e) => { CT.entry = +e.target.value; drawPnl(); });
  drawPrice(); drawPnl(); renderTimeline(d.timeline);
}

// ---------------- contract price chart
function weekly(daily) {
  const out = [];
  for (const c of daily) {
    const d = new Date(c.time + "T00:00:00Z");
    const monday = new Date(d - ((d.getUTCDay() + 6) % 7) * 864e5).toISOString().slice(0, 10);
    const w = out.at(-1);
    if (w && w.time === monday) { w.high = Math.max(w.high, c.high); w.low = Math.min(w.low, c.low); w.close = c.close; w.volume += c.volume; }
    else out.push({...c, time: monday});
  }
  return out;
}
const sma = (cs, n) => cs.map((c, i) => i < n - 1 ? null : {time: c.time, value: cs.slice(i - n + 1, i + 1).reduce((a, x) => a + x.close, 0) / n}).filter(Boolean);
function ema(cs, n) { const k = 2 / (n + 1); let e = null; return cs.map((c) => ({time: c.time, value: e = e === null ? c.close : c.close * k + e * (1 - k)})); }

function currentCandles() {
  const cd = CT.data.candles;
  if (CT.interval === "1w") return weekly(cd["1d"] || []);
  return cd[CT.interval] || [];
}

function drawPrice(keepRange = false) {
  const el = $("#ct-price");
  const prevRange = keepRange && CT.chart ? CT.chart.timeScale().getVisibleLogicalRange() : null;
  if (CT.chart) { CT.chart.remove(); CT.chart = null; }
  const candles = currentCandles(), intraday = ["1h", "15m"].includes(CT.interval);
  $("#ct-int-note").textContent = intraday ? "Yahoo keeps only about one session of intraday history for options"
    : `${candles.length} ${CT.interval === "1w" ? "weeks" : "trading days"} · back to the contract's first trade`;
  $("#ct-range").style.display = intraday ? "none" : "";
  if (!candles.length || !window.LightweightCharts) {
    el.innerHTML = `<p class="muted pad">No ${intraday ? "intraday" : ""} trade history from Yahoo for this contract yet</p>`; $("#ct-ohlc").innerHTML = ""; return;
  }
  el.innerHTML = "";
  const chart = LightweightCharts.createChart(el, chartOpts(460, intraday));
  const up = css("--up"), down = css("--down"), T = CT.tools;
  chart.priceScale("right").applyOptions({mode: T.log ? 1 : 0});
  const main = chart.addCandlestickSeries({upColor: up, downColor: down, wickUpColor: up, wickDownColor: down, borderVisible: false,
    priceFormat: {type: "price", precision: 2, minMove: 0.01}});
  main.setData(candles.map(({time, open, high, low, close}) => ({time, open, high, low, close})));
  if (T.volume) {
    const vol = chart.addHistogramSeries({priceScaleId: "vol", priceFormat: {type: "volume"}, lastValueVisible: false, priceLineVisible: false});
    chart.priceScale("vol").applyOptions({scaleMargins: {top: 0.82, bottom: 0}});
    vol.setData(candles.map((c) => ({time: c.time, value: c.volume, color: (c.close >= c.open ? up : down) + "55"})));
  }
  if (T.sma) chart.addLineSeries({color: css("--series-7"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false}).setData(sma(candles, 20));
  if (T.ema) chart.addLineSeries({color: css("--series-2"), lineWidth: 2, priceLineVisible: false, lastValueVisible: false}).setData(ema(candles, 9));
  if (T.under && !intraday && CT.data.underlying_daily?.length) {
    chart.applyOptions({leftPriceScale: {visible: true}});
    const u = CT.interval === "1w" ? weekly(CT.data.underlying_daily.map((x) => ({time: x.time, open: x.value, high: x.value, low: x.value, close: x.value, volume: 0})))
      .map((w) => ({time: w.time, value: w.close})) : CT.data.underlying_daily;
    chart.addLineSeries({priceScaleId: "left", color: css("--text-muted"), lineWidth: 1.5, lineStyle: 0, priceLineVisible: false,
      title: CT.data.symbol.replace("^", "")}).setData(u);
  }
  if (T.mark && isNum(CT.data.contract.mark)) {
    main.createPriceLine({price: CT.data.contract.mark, color: css("--accent"), lineWidth: 1, lineStyle: 2, axisLabelVisible: true, title: "mark"});
  }
  for (const lv of CT.levels) main.createPriceLine({price: lv, color: css("--series-5"), lineWidth: 1, lineStyle: 0, axisLabelVisible: true, title: "level"});

  // OHLC readout follows the crosshair, and shows the last bar otherwise
  const ohlc = (c) => c ? `<b>${typeof c.time === "number" ? new Date(c.time * 1000).toLocaleString(LOCALE, {month: "short", day: "numeric", hour: "numeric", minute: "2-digit"}) : shortDate(c.time)}</b>` +
    ` O <b>${fmt(c.open)}</b> H <b>${fmt(c.high)}</b> L <b>${fmt(c.low)}</b> C <b>${fmt(c.close)}</b>` +
    (isNum(c.volume) ? ` Vol <b>${int(c.volume)}</b>` : "") : "";
  const byTime = new Map(candles.map((c) => [String(c.time), c]));
  $("#ct-ohlc").innerHTML = ohlc(candles.at(-1));
  chart.subscribeCrosshairMove((param) => { $("#ct-ohlc").innerHTML = ohlc(param.time !== undefined ? byTime.get(String(param.time)) : candles.at(-1)); });
  chart.subscribeClick((param) => {
    if (!CT.drawing || !param.point) return;
    const price = main.coordinateToPrice(param.point.y);
    if (isNum(price)) { CT.levels.push(+price.toFixed(2)); CT.drawing = false; $("#ct-draw").classList.remove("on"); el.classList.remove("drawing"); drawPrice(true); }
  });
  CT.chart = chart;
  if (prevRange) chart.timeScale().setVisibleLogicalRange(prevRange);
  else setRange(+($("#ct-range button.on")?.dataset.r || 0));
}

function setRange(bars) {
  if (!CT.chart) return;
  const n = currentCandles().length;
  if (!bars || ["1h", "15m"].includes(CT.interval)) { CT.chart.timeScale().fitContent(); return; }
  const b = CT.interval === "1w" ? Math.max(2, Math.round(bars / 5)) : bars;
  CT.chart.timeScale().setVisibleLogicalRange({from: Math.max(0, n - b) - 0.5, to: n - 0.5 + 3});
}

function zoom(how) {
  if (!CT.chart) return;
  const ts = CT.chart.timeScale();
  if (how === "fit") { ts.fitContent(); return; }
  const r = ts.getVisibleLogicalRange();
  if (!r) return;
  const mid = (r.from + r.to) / 2, half = (r.to - r.from) / 2 * (how === "in" ? 0.6 : 1.6);
  ts.setVisibleLogicalRange({from: mid - Math.max(half, 2), to: mid + Math.max(half, 2)});
}

// ---------------- P&L
function drawPnl() {
  const d = CT.data, pv = d.pnl, c = d.contract;
  const sign = CT.side === "long" ? 1 : -1, mult = d.multiplier * CT.qty, entry = isNum(CT.entry) ? CT.entry : c.mark || 0;
  const pl = (vals) => pv.x.map((x, i) => [x, sign * (vals[i] - entry) * mult]);
  const expC = css("--accent"), todayC = css("--series-2"), halfC = css("--series-7");
  $("#lg-pnl").innerHTML = legend([["At expiry", expC], ["Today", todayC], [`Halfway (${Math.round(d.dte / 2)} days)`, halfC, true]]);
  const be = c.kind === "call" ? c.strike + entry : c.strike - entry;
  svgChart($("#ch-pnl"), {
    height: 300, hline: 0, snap: false, xFmt: (v) => fmt(v, 0), yFmt: (v) => "$" + big(v),
    series: [{type: "line", data: pl(pv.expiry), color: expC, width: 2.5}, {type: "line", data: pl(pv.today), color: todayC},
             {type: "line", data: pl(pv.halfway), color: halfC, dash: "5 4", width: 1.5}],
    vlines: [{x: d.spot, label: `spot ${fmt(d.spot)}`, color: css("--text-secondary")}, {x: be, label: `breakeven ${fmt(be)}`, row: 1, color: expC}],
    tooltip: (x) => {
      const i = pv.x.reduce((b, v, j) => Math.abs(v - x) < Math.abs(pv.x[b] - x) ? j : b, 0);
      const row = (l, v) => `<br>${l} ${sgn(sign * (v[i] - entry) * mult)}`;
      return `<b>${esc(d.symbol.replace("^", ""))} at ${fmt(pv.x[i])}</b>` + row("Expiry", pv.expiry) + row("Today", pv.today) + row("Halfway", pv.halfway);
    }});
  const premium = entry * mult;
  const maxProfit = CT.side === "long" ? (c.kind === "call" ? "Unlimited" : "$" + fmt((c.strike - entry) * mult)) : "$" + fmt(premium);
  const maxLoss = CT.side === "long" ? "$" + fmt(premium) : (c.kind === "call" ? "Unlimited" : "$" + fmt((c.strike - entry) * mult));
  $("#pnl-read").innerHTML = tileHTML("Premium " + (CT.side === "long" ? "paid" : "received"), "$" + fmt(premium)) +
    tileHTML("Max profit", maxProfit) + tileHTML("Max loss", maxLoss) + tileHTML("Breakeven", fmt(be), "stock price at expiry");
}

// ---------------- timeline
function renderTimeline(t) {
  const start = new Date(t.today), end = new Date(t.expiry), span = Math.max(end - start, 864e5);
  const pos = (iso) => Math.min(100, Math.max(0, (new Date(iso) - start) / span * 100));
  const notes = t.notes.map((n) => `<div class="${n.severity}">${esc(n.text)}</div>`).join("");
  const marks = t.events.map((e) => `<span class="mk ${e.kind} ${e.severity === "high" ? "high" : ""}" style="left:${pos(e.date)}%"
      title="${esc(shortDate(e.date) + " · " + e.name)}"></span>`).join("");
  const list = t.events.map((e) => `<div class="tl-row ${e.severity}">
      <div class="d">${shortDate(e.date)}<small>${e.days === 0 ? "today" : `in ${e.days} day${e.days === 1 ? "" : "s"}`}</small></div>
      <span class="dot ${e.kind}"></span>
      <div><b>${esc(e.name)}</b>${e.severity !== "info" ? ` <span class="badge">${e.severity === "high" ? "⚠ likely affects result" : "worth considering"}</span>` : ""}
        <div class="detail">${esc(e.detail)}</div></div></div>`).join("");
  $("#ct-timeline").innerHTML = `<div class="tl-notes">${notes}</div>
    <div class="tl-track"><div class="line"></div><span class="today" title="Today"></span>${marks}
      <span class="end l">Today ${shortDate(t.today)}</span><span class="end r">Expiry ${shortDate(t.expiry)}</span></div>
    <div class="tl-list">${list}</div>
    ${t.events.length <= 1 ? '<p class="muted">No earnings, dividend or macro events before expiry</p>' : ""}`;
}

window.redrawContract = () => {
  if (state.view === "contract" && CT.data) { drawPrice(true); drawPnl(); }
  if (state.view === "quote" && QT.data) drawQuote();
};

// ------------------------------------------------------------------ Quote (underlying)
/* TODO(DAISY): in the terminal, "Quote" should navigate to the underlying's page instead of this view. */
const QT = {data: null, chart: null, period: "6mo"};

async function openQuote(symbol = state.sel?.symbol || state.symbol) {
  closePanel();
  showView("quote");
  $("#qt-title").textContent = symbol.replace("^", "");
  QT.symbol = symbol;
  await loadQuote();
}

async function loadQuote() {
  busy(true);
  try {
    QT.data = await api(`/api/underlying/${encodeURIComponent(QT.symbol)}?period=${QT.period}&interval=1d`);
    renderSummary($("#qt-summary"), QT.data.summary);
    drawQuote();
  } catch (e) { toast(e.message); }
  finally { busy(false); }
}

function drawQuote() {
  if (QT.chart) { QT.chart.remove(); QT.chart = null; }
  QT.chart = candleChart($("#qt-chart"), QT.data.candles, false, 380);
}

document.addEventListener("DOMContentLoaded", () => {
  $("#ct-trade").addEventListener("click", trade);
  $("#ct-watch").addEventListener("click", () => addToWatchlist());
  $("#ct-quote").addEventListener("click", () => openQuote(CT.data?.symbol));
  $$("#qt-period button").forEach((b) => b.addEventListener("click", () => {
    QT.period = b.dataset.p; $$("#qt-period button").forEach((x) => x.classList.toggle("on", x === b)); loadQuote();
  }));
});
