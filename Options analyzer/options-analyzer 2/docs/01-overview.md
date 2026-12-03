# 1. Overview & workflow

The page follows the "Front End flow" diagram and the *Options page workflow* document step by step.
This file maps each step to what you see and where the numbers come from.

## Step 1: Type in a ticker

`GET /api/load/{ticker}` → `OptionsEngine.load()`

* `SPX`, `NDX`, `RUT`, `VIX`, `XSP`, `SPXW`… are mapped to Yahoo's index symbols (`^SPX`…) in
  `data/base.py → INDEX_ALIASES`.
* Yahoo's `quoteType` says whether the ticker is an **EQUITY**, **ETF** or **INDEX**. Stock and ETF options are
  American-style, and index options are European-style and cash-settled. The badge in the summary shows which.
* **All three are priced with Black-Scholes.** For American contracts, the Timeline (step 2d) lists the dates
  where early exercise or other model assumptions matter, so the analyst can adjust.
* Invalid ticker or no listed options → red banner asking for a new ticker. A quote more than 30 minutes old
  during market hours → yellow "old data" banner (`OPT_STALE_MINUTES`).

## Step 2a: Quote summary

| Tile | Source |
|---|---|
| Price, Change, % Change, Bid, Ask, Volume, Open, High, Low, 52-week range | Yahoo quote (`Ticker.info`) |
| Close | today's close when the market is closed, otherwise "Prev close" |
| Pre-market / After hours | Yahoo pre/post-market price, shown only in those sessions |
| Current IV | ATM implied vol of the expiry closest to 30 DTE, solved by us from option marks |
| IV Change | Current IV minus the IV saved for the previous session (local database) |
| IV Rank, 52-week IV | from saved daily IV; HV30 stand-in until 20 days exist (see docs/03) |
| 25Δ Skew | IV(25-delta put) − IV(25-delta call), same ~30 DTE expiry |

## Step 2b: DTE dropdown

Built by `analysis/expiries.py` from the listed expirations:
the next 5 expirations, then one per week to 30 DTE (the week's last expiry, normally Friday), then
45, 60, 90 DTE, then 120, 150, 180… to the furthest listed date. Targets snap to the nearest listed
date. For example, "47 DTE · Jan 16 '27 (≈45)" means the 45-DTE slot landed on Jan 16.

## Step 2c: Options table

Classic layout with calls on the left, the strike in the middle and puts on the right. Each side shows:
Bid | Ask | Last | Mark | Mark Chg | Volume | Open Int | Intrinsic | Delta | IV.

* **Mark** = (bid + ask) / 2.
* **IV and Delta are solved by the analyzer** from the mark with Black-Scholes (Yahoo's IV column is
  used only if the mark can't be solved).
* 25 strikes each side of the price. **Show all strikes** shows the full chain.

## Step 2d: Selecting a contract

Clicking any call or put cell (or a heatmap tile) opens the contract panel: **Bid | Ask | Mark | Mark Chg**
and four actions:

* **Analyze contract** opens the analysis view:
  1. *Contract price* candles back to the contract's first trade (daily or weekly; hourly and 15-minute cover
     only the latest session because that's all Yahoo keeps), with zoom, range buttons, SMA 20, EMA 9, volume,
     a mark line, the underlying on a second axis, log scale and drawn levels. *P&L*:
     long/short, quantity, entry price, with curves at expiry, today and halfway to expiry.
  2. *Contract summary*, *Greeks* (per share and per contract), *IV summary & realized volatility*
     (10/20/30/60 day), *Probabilities* (finish ITM, profit if long/short, touch, expected move).
  3. *Timeline*: earnings, ex-dividend (announced or estimated from past spacing) and FOMC/CPI/jobs
     dates before expiry, each with what it means for the Black-Scholes numbers.
* **Quote** shows the underlying's summary and price chart. In DAISY this will open the underlying's page.
* **Add to watchlist** saves the contract locally (Watchlist tab shows live marks and change since added).
* **Trade** is a placeholder for now. It will open DAISY's order form after integration.

## Step 3: Heatmap

Every expiry from the DTE dropdown side by side: strikes down the side, expiries across the top. Each tile
compares the call and the put at that strike for the chosen metric (default **open interest**; also volume, IV,
mark, mark change, delta): **green when calls dominate, red when puts dominate**, paler when it's close or thin.
Clicking a tile opens the contract panel with a Call / Put switch.

## Step 4: Charts for the selected DTE

* **Open interest** and **Volume** by strike (calls vs puts), with the spot price and max pain.
* **IV skew**: call and put IV against strike.
* **Implied probability distribution**: the market's distribution of the price at expiry
  (Breeden-Litzenberger) compared with a lognormal curve at ATM IV, with the ±1σ range.
* Summary tiles: put/call ratios, max pain, ATM IV, expected move, ATM straddle price, 25Δ skew.
