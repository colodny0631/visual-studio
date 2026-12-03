# DAISY Options Analyzer

A standalone options-analysis page for the ABG / DAISY terminal. It runs on its own (it doesn't touch or
connect to the main terminal yet) and uses the terminal's stack and look: **FastAPI + uvicorn** for the
Python side, **plain HTML/CSS/JavaScript** for the page, **TradingView Lightweight Charts** for candles, and
the terminal's colour tokens with light/dark themes. Data is **live from Yahoo Finance via yfinance**.

```
Type a ticker ─► quote summary + options chain for the nearest expiry
              ├─ DTE dropdown (next 5, weeklies to 30 DTE, 45/60/90, then every 30 days)
              ├─ Heatmap (strike × expiry, open interest by default)
              ├─ Charts (OI, volume, IV skew, implied probability distribution)
              └─ click any contract ─► Bid | Ask | Mark | Mark Chg
                                       ├─ Analyze: candles, P&L, Greeks, IV, RV, probabilities, timeline
                                       ├─ Quote: the underlying
                                       ├─ Add to watchlist
                                       └─ Trade (placeholder until DAISY integration)
```

## 1. First-time setup (once per computer)

You need **Python 3.10 or newer** ([python.org](https://www.python.org/downloads/); on Windows tick
"Add python.exe to PATH" in the installer) and **VS Code** with the **Python** extension.

**Easiest: double-click the starter**

| Mac | Windows |
|---|---|
| `Start Analyzer.command` (first time: right-click → Open) | `Start Analyzer.bat` |

The first run creates a private Python environment in `.venv/` and installs the packages (about a minute).
Later runs start in seconds. Your browser opens at **http://127.0.0.1:8050**.

**Or set it up in the VS Code terminal** (Terminal → New Terminal):

```bash
# Mac / Linux
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt

# Windows (PowerShell)
py -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
```

Then in VS Code: `Cmd/Ctrl+Shift+P` → **Python: Select Interpreter** → pick the one in `.venv`.

## 2. Run it from VS Code

Open this folder in VS Code (File → Open Folder), press **F5**, and choose:

* **Options Analyzer (live data)**: the normal mode.
* **Options Analyzer (demo data, offline)**: synthetic data with a red DEMO banner. It's useful for
  practising or presenting without internet, or when Yahoo is rate-limiting.
* **Run tests**: the offline test suite.

Stop it with the red square (Shift+F5). From a terminal: `python run.py`, `python run.py --demo` or
`python run.py --port 9000`. The terminal uses port 8000 and the analyzer uses 8050, so both can run at once.

## 3. Using the page

* **Ticker**: stocks (`AAPL`), ETFs (`SPY`) and indexes (`SPX`, `NDX`, `RUT`, `VIX`, `XSP`; the `^` is
  added for you). An invalid ticker, or one without options, shows a red banner asking for a new ticker.
  If the quote is more than 30 minutes old while the market is open, a yellow "old data" banner appears.
* **Auto-refresh**: every 60 seconds while the market is open (the green dot in the top bar). **↻ Refresh** reloads
  now. Yahoo's free quotes can be up to 15 minutes delayed.
* **Chain**: calls on the left, puts on the right, 25 strikes each side of the price (tick **Show all
  strikes** for the rest). Shaded cells are in the money, and the blue line marks the current price.
* **Hover** any dotted-underlined label for an explanation of the number.

### Numbers that build up over time (read this once)

yfinance has **no history of implied volatility**, and its "change" column is the change in the *last
traded* price, not the mark. So the analyzer saves its own history in `data/analyzer.db`:

* **IV Rank / 52-week IV / IV Change**: every time you load a ticker, today's ~30-day ATM IV is saved.
  Until 20 trading days are saved, IV Rank uses **30-day realized volatility** as a stand-in (the tile says
  so). IV Change appears from the second day.
* **Mark Change**: whenever you view a chain **while the market is closed**, the marks are saved as
  closing marks. The next session, Mark Change = mark − closing mark. Until then it shows Yahoo's
  last-price change, and the footnote under the chain says so.

**Tip:** load your usual tickers once after 4 PM ET each day to build both histories quickly.

## 4. Project layout

```
options-analyzer/
├── run.py                     start the server and open the browser
├── Start Analyzer.command/.bat  double-click starters (Mac / Windows)
├── requirements.txt           packages to install
├── abg_options/
│   ├── config.py              every setting (port, strikes shown, refresh, cache times...)
│   ├── engine.py              OptionsEngine: glues data + maths into what each page part needs
│   ├── errors.py              friendly error types (invalid ticker, no options, Yahoo down)
│   ├── data/
│   │   ├── yahoo.py           all yfinance calls live here
│   │   ├── demo.py            offline synthetic data (tests and --demo)
│   │   ├── cache.py           short-lived memory cache so Yahoo isn't hit repeatedly
│   │   ├── store.py           SQLite: IV history, closing marks, watchlist
│   │   └── base.py            the data-source interface + index aliases (SPX -> ^SPX)
│   ├── analysis/              pure maths, with no internet or database
│   │   ├── blackscholes.py    prices, Greeks, implied vol, probabilities
│   │   ├── chain.py           builds the options table (mark, IV, Greeks, intrinsic, max pain)
│   │   ├── expiries.py        the DTE dropdown rules
│   │   ├── volatility.py      realized vol, ATM IV, 25-delta skew, IV rank
│   │   ├── distribution.py    implied probability distribution (Breeden-Litzenberger)
│   │   ├── pnl.py             P&L curves
│   │   ├── timeline.py        earnings / ex-dividend / macro events + Black-Scholes caveats
│   │   └── calendar.py        market hours, holidays, FOMC/CPI/jobs dates
│   └── api/
│       ├── server.py          the web routes (/api/...)
│       └── static/            the page: index.html, app.css, app.js, charts.js, contract.js
├── tests/                     offline tests (pytest)
├── docs/                      how everything works, in detail
└── data/                      created on first run: analyzer.db (safe to delete)
```

## 5. Documentation

1. [Overview & workflow](docs/01-overview.md): what each part of the page does and where its numbers come from
2. [Architecture](docs/02-architecture.md): layers, request flow, caching, where to change things
3. [Data](docs/03-data.md): every yfinance call, its limits, and the local database
4. [Calculations](docs/04-calculations.md): every formula (Black-Scholes, IV, skew, IV rank, probabilities, distribution, max pain)
5. [The page (front end)](docs/05-frontend.md): files, views and recipes (add a column, a heatmap metric, a chart)
6. [Maintenance & DAISY integration](docs/06-maintenance-and-integration.md): yearly upkeep, troubleshooting, the plan for connecting to the terminal

## 6. Tests

```bash
pytest -q        # 26 offline tests, about 2 seconds
```

They run on the demo data source, so they never depend on Yahoo. The maths tests check textbook values
(Hull) and finite differences.

*Educational use only. Not investment advice.*
