# 2. Architecture

## Layers

```
 Browser  (index.html + app.js / charts.js / contract.js)
    │  fetch("/api/...")  JSON
    ▼
 api/server.py        FastAPI routes: thin wrappers, turn errors into {"error": {code, message}}
    │
    ▼
 engine.py            OptionsEngine: one method per page action; caches; assembles the JSON
    │            │
    ▼            ▼
 analysis/*      data/*
 pure maths      yahoo.py (yfinance) or demo.py ─ cache.py ─ store.py (SQLite)
```

The rule that keeps the project maintainable is that **each layer only calls the one below it.**

* `analysis/` never fetches anything. Its functions take numbers and return numbers, so they're easy to
  test and to reuse in DAISY.
* `data/` never calculates anything except tidying Yahoo's output.
* `engine.py` is the only place that knows both.
* The page never calculates finance. It only formats and draws, plus the P&L for your quantity/side, which
  is simple arithmetic on curves the server sends.

## What happens when you type a ticker

1. `app.js → loadTicker()` calls `GET /api/load/AAPL`.
2. `server.py → load()` calls `engine.load("AAPL")`:
   1. `resolve()` normalises the symbol (`SPX` → `^SPX`).
   2. `_quote()` fetches the quote (cached 15 s). An unknown ticker raises `InvalidTicker` (HTTP 404).
   3. `_expirations()` gets the listed dates, and `build_dte_menu()` builds the dropdown.
   4. `summary()` builds the quote summary. It fetches the ~30-DTE chain for Current IV and skew, saves
      today's IV snapshot and reads the IV history for IV Rank.
   5. `chain_view()` builds the first expiry's table, chart data and implied distribution.
3. The page renders everything, then fetches `/api/heatmap/AAPL` in the background.

## Threads and speed

FastAPI runs each `def` route on a worker thread, so a slow Yahoo call never freezes other requests.
The heatmap fetches all its expiries in parallel (6 at a time, `engine.pool`). Typical timings on live
data: first load 2–3 s, changing DTE under 1 s, heatmap 2–4 s.

## Caching (`data/cache.py`)

Each piece of data is kept in memory for a short time (`config.py → ttl_*`):

| Data | Kept for |
|---|---|
| Quote | 15 s |
| Raw and processed chain | 30 s |
| Daily history | 10 min (intraday 2 min) |
| Expirations | 15 min |
| Rate, dividends, earnings calendar | 1 h |

If two requests ask for the same thing at once, only one goes to Yahoo, and the other waits for its answer.

## Errors

`errors.py` defines `InvalidTicker`, `NoOptions`, `DataUnavailable` and `BadRequest`. `server.py` turns
them into JSON (`{"error": {"code": "invalid_ticker", "message": "..."}}`). The page reads `code` to
decide what to show, for example the red "enter a new ticker" banner.

## Where to change things

| I want to… | Change |
|---|---|
| show more or fewer strikes, refresh more or less often, change the port | `config.py` or `.env` (`OPT_STRIKES_EACH_SIDE`, `OPT_REFRESH_SECONDS`, `OPT_PORT`) |
| change the DTE dropdown rules | `analysis/expiries.py → build_dte_menu()` |
| add a column to the chain | `analysis/chain.py → side_contracts()` (compute it) + `static/app.js → COLS` (show it) |
| add a heatmap metric | `engine.py → heatmap() → cell()` + `<select id="heat-metric">` in index.html + `HEAT` in charts.js |
| change a formula | the matching file in `analysis/`, then run `pytest` |
| add an event type to the timeline | `analysis/timeline.py → build_timeline()` |
| use a different data vendor | write a class like `data/yahoo.py` with the same methods (see `data/base.py`), return it from `data/__init__.py → make_source()` |
| add Monte Carlo probabilities | new `analysis/montecarlo.py`, call it in `engine.analyze()`, show it in `contract.js` (Probabilities card) |
