# 6. Maintenance & DAISY integration

## Regular upkeep

| When | What |
|---|---|
| Every December | Add next year's official **FOMC**, **CPI** and **jobs report** dates to `analysis/calendar.py` (Fed and BLS websites). Until you do, those months are estimated and labelled. You can also list your own events in `data/calendar.json` |
| If loading breaks for every ticker | `pip install -U yfinance` (Yahoo changed something) and restart |
| After changing any `.py` file | run `pytest -q`. Restart the server (F5 again) to pick up Python changes. Static files only need a browser reload |

## Troubleshooting

| Symptom | Cause / fix |
|---|---|
| `Missing package (fastapi)` | the `.venv` isn't selected or set up: see README §1 |
| "Address already in use" | another copy is running. Stop it, or `python run.py --port 8060` |
| "Yahoo is rate-limiting requests" | wait a minute. Avoid many reloads in a row |
| Red "isn't a valid ticker" banner | check the symbol. For indexes type `SPX`, not `SPX.X` |
| IV Rank says "HV30 stand-in" | normal until 20 days of IV are saved: see docs/03 |
| Mark Chg footnote about last price | normal until a closing mark is saved: load the ticker after 4 PM ET |
| Contract candles empty | Yahoo has no trade history for that contract yet (common for far OTM / new strikes) |
| Page looks unstyled after editing CSS | hard-reload the browser (Cmd/Ctrl+Shift+R) |
| Mac says the .command file can't be opened | right-click → Open once, or `chmod +x "Start Analyzer.command"` |

Server logs appear in the VS Code terminal. Run with debugging (F5) to stop at breakpoints in any `.py` file.

## Plan for connecting to the DAISY terminal

The analyzer was built so the merge is mostly moving files:

1. **Python package**: copy `abg_options/analysis/` into the terminal as `abg/options/` (its own
   `abg/analysis/options.py` already has Black-Scholes. Keep one and point the other's imports at it).
   Replace `analysis/calendar.py` with imports of `abg.live.market_hours` and `abg.markets.calendar`,
   since it's a copy of those.
2. **Data**: write a small adapter that implements `data/base.py → DataSource` on top of the terminal's
   provider router (`abg/providers/router.py`), so options get the terminal's failover and caching. Or keep
   `YahooSource` as one provider.
3. **API**: move the routes from `api/server.py` into a new `abg/api/options_routes.py` with an
   `APIRouter(prefix="/api/options")`, created with the terminal's shared engine in `lifespan`.
4. **Page**: add an "Options" tab to the terminal's `index.html`, paste the analyzer's `<main>` sections,
   append the "options analyzer" part of `app.css`, and include `charts.js` / `contract.js` (rename
   helpers that clash with the terminal's `app.js`: `$`, `fmt`, `state`, `api`, `toast`).
5. **Finish the placeholders**: `trade()` → the terminal's order form or Alpaca paper bridge.
   `openQuote()` → the terminal's Analyze tab for that symbol. The watchlist → the terminal's portfolio
   watchlist (`abg/portfolio/store.py`).
6. **Database**: move `iv_history` and `mark_close` into the terminal's data directory so the history keeps building.
