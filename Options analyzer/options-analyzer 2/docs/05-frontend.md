# 5. The page (front end)

Plain HTML, CSS and JavaScript, the same as the terminal: no build step and no npm. Edit a file, save, and
reload the browser (Cmd/Ctrl+Shift+R forces a fresh copy).

| File | What's in it |
|---|---|
| `static/index.html` | the page skeleton: top bar, the four views (Analyzer, Analyze contract, Quote, Watchlist) and the contract panel |
| `static/app.css` | styles. The top part is copied from the terminal (colour tokens, cards, tables, light/dark). The part below the **options analyzer** comment is new |
| `static/app.js` | helpers (`fmt`, `pct`, `api`…), loading a ticker, quote summary, DTE dropdown, chain table, contract panel, watchlist, auto-refresh |
| `static/charts.js` | `svgChart()` (strike-axis charts), the Charts tab, the heatmap |
| `static/contract.js` | Analyze-contract view (candles, P&L, cards, timeline) and the Quote view |
| `static/vendor/fonts/` | the Unbounded font used for the DAISY wordmark (SIL Open Font License) |
| `static/vendor/lightweight-charts.js` | TradingView Lightweight Charts 4.2.3, the same file as the terminal, used for candlesticks |

## State

Everything the page knows lives in one object, `state` (app.js): the current `symbol`, `summary`,
`menu` (DTE list), `expiry`, `chain`, `heat`, the selected contract `sel`, and the current `view`/`sub` tab.
The Analyze view keeps its data in `CT`, and the Quote view in `QT`.

## Views

`showView("analyzer" | "contract" | "quote" | "watchlist")` shows one `<main>` and hides the others.
`showSub("chain" | "heatmap" | "charts")` switches the tabs inside the Analyzer.

## Theme

The colours are CSS variables (`--accent`, `--series-1`…) defined for light and dark in `app.css`. The ◐
button stores the choice under the same key the terminal uses (`abg-theme`), so both apps follow one setting.
The charts read the colours when they draw, so they redraw on theme change.

## Recipes

**Add a column to the chain** (e.g. Gamma)
1. Make sure the field exists in the API: `gamma` is already returned by `analysis/chain.py → side_contracts()`.
2. Add `{k: "gamma", h: "Gamma", f: (v) => fmt(v, 4)}` to `COLS` in `app.js`. Calls mirror the order automatically.

**Add a heatmap metric** (e.g. Gamma)
1. `engine.py → heatmap() → cell()`: add `"g": x["gamma"]`.
2. `index.html`: `<option value="g">Gamma</option>` in `#heat-metric`.
3. `charts.js → HEAT`: `g: {name: "gamma", f: (v) => fmt(v, 4), dom: share, fn: "which side has more gamma"}`.
   Each tile compares the call and put: `dom` returns −1 (puts dominate, red) to +1 (calls dominate, green).

**Footnotes**: the short grey line under a number is the `fn` argument of `tileHTML()` / `block()`. Keep them plain and without a full stop.

**Change the default heatmap metric**: `state.heatMetric` in app.js and the `selected` option in index.html.

**Add a chart to the Charts tab**: add a card with a `<div id="ch-new" class="svgchart">` in index.html,
then call `svgChart($("#ch-new"), {series: [{type: "line", data: [[x, y], …], color: css("--series-3")}], …})`
inside `renderChartsTab()`. The options are documented at the top of charts.js.

## Placeholders for DAISY

Search the code for `TODO(DAISY)`:
* `app.js → trade()`: Trade button (shows a message for now).
* `contract.js → openQuote()`: will navigate to the terminal's underlying page.
