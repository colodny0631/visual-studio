# 3. Data

## yfinance calls (`data/yahoo.py`)

| Method | yfinance call | Used for |
|---|---|---|
| `quote()` | `Ticker(sym).info` | price, change, bid/ask, volume, OHLC, 52-week range, pre/post-market, quote time, type (EQUITY/ETF/INDEX), next earnings timestamp |
| `expirations()` | `Ticker(sym).options` | DTE dropdown |
| `chain()` | `Ticker(sym).option_chain("YYYY-MM-DD")` | calls + puts: bid, ask, last, change, volume, open interest, Yahoo IV |
| `history()` | `Ticker(sym).history(period, interval)` | realized volatility (1 year daily), Quote chart, and **contract candles** (`Ticker("AAPL261218C00350000")`) |
| `dividends()` | `Ticker(sym).dividends` | dividend yield (trailing 12 months) and estimated future ex-dates |
| `calendar()` | `Ticker(sym).calendar` | next earnings date, announced ex-dividend date |
| `risk_free_rate()` | `Ticker("^IRX").history()` | 13-week T-bill yield ÷ 100 (falls back to `OPT_FALLBACK_RATE`) |

### Known limits of Yahoo's free data

* **Delays**: quotes are usually 15 minutes delayed, and option bid/ask may lag the stock.
* **Open interest** updates once a day, before the open. New daily expiries (e.g. SPXW 1-DTE) often show 0.
* **Contract candles**: thinly traded contracts have gaps, and hourly history covers only about a month.
* **Index chains**: on monthly expiries `^SPX` lists both **SPX** (AM-settled) and **SPXW** (PM-settled)
  at the same strikes. The table can show one per strike, so it keeps the root with more open interest
  and shows it in the header ("root SPXW").
* **Rate limiting**: heavy use can get "Too Many Requests". Wait a minute. The cache keeps normal use well
  below the limit.
* Yahoo changes its endpoints now and then, and yfinance usually catches up within days. If loading suddenly
  fails for every ticker, run `pip install -U yfinance`.

## Local database (`data/analyzer.db`, `data/store.py`)

Created automatically. It's safe to delete (you lose the saved IV history, closing marks and watchlist).
Demo mode uses `data/demo.db`, so practice data never mixes with real data.

| Table | Written when | Read for |
|---|---|---|
| `iv_history(symbol, day, atm_iv, skew25)` | every summary load (last value of the day wins) | IV Rank, IV percentile, 52-week IV, IV Change |
| `mark_close(contract, day, mark)` | a chain is built **while the market is closed** | Mark Change next session |
| `watchlist(...)` | "Add to watchlist" | Watchlist tab |

**Day** is the trading session the prices belong to (`calendar.current_session_day()`). Saturday's or
Monday-8-AM loads count for the previous session.

### Why the stand-ins

* *IV Rank* needs a year of IV and Yahoo has none. Until 20 days are saved (`OPT_IV_HISTORY_MIN_DAYS`), the
  rank compares current IV with the range of **30-day realized volatility** over the past year. That's a
  reasonable proxy (IV and RV move together) but not the same thing, so the tile labels it.
* *Mark Change* needs yesterday's closing mark. Until one is saved, the table shows Yahoo's change in the
  **last traded price**, and the footnote says so.

## Demo data (`data/demo.py`)

The same interface with synthetic prices: a random walk per ticker (fixed seed), a skewed volatility
smile, Black-Scholes prices with spreads, and plausible open interest. It's used by the tests and
`python run.py --demo`, and it's always flagged with a red banner.
