# 4. Calculations

Notation: S = underlying price, K = strike, T = years to expiry, r = risk-free rate, q = dividend yield,
σ = volatility, N() = standard normal CDF, n() = its density. All are decimals (0.25 = 25 %).

## Inputs

* **T** = time from now to **4:00 PM New York on the expiry date** ÷ 365 days (`chain.years_to_expiry`).
  It's never below one minute. AM-settled index contracts actually settle at the open, which only matters
  on the last day.
* **r** = 13-week T-bill yield (`^IRX`) ÷ 100, continuously compounded.
* **q** = ln(1 + trailing-12-month dividends ÷ S). It's 0 for indexes.

## Black-Scholes-Merton (`analysis/blackscholes.py`)

```
d1 = [ln(S/K) + (r − q + σ²/2)·T] / (σ√T)        d2 = d1 − σ√T
Call = S·e^(−qT)·N(d1) − K·e^(−rT)·N(d2)
Put  = K·e^(−rT)·N(−d2) − S·e^(−qT)·N(−d1)
```

| Greek | Call | Put | Unit shown |
|---|---|---|---|
| Delta | e^(−qT)·N(d1) | −e^(−qT)·N(−d1) | per $1 |
| Gamma | e^(−qT)·n(d1) / (S·σ·√T) | same | per $1 |
| Theta | [−S·e^(−qT)·n(d1)·σ/(2√T) − rK·e^(−rT)·N(d2) + qS·e^(−qT)·N(d1)] / 365 | [… + rK·e^(−rT)·N(−d2) − qS·e^(−qT)·N(−d1)] / 365 | per calendar day |
| Vega | S·e^(−qT)·n(d1)·√T / 100 | same | per 1 vol point |
| Rho | K·T·e^(−rT)·N(d2) / 100 | −K·T·e^(−rT)·N(−d2) / 100 | per 1 % rate |

"Per contract" values multiply by 100 (the contract multiplier).

**Why Black-Scholes for American options?** That was a deliberate choice: one transparent model for
everything. Its known blind spots for American contracts are early exercise before an ex-dividend date
(calls) and early exercise of deep in-the-money puts. Both are flagged on the Timeline (see below).

## Mark, implied volatility, intrinsic value

* **Mark** = (bid + ask) / 2. If there's no ask, the last price is used.
* **IV** solves Black-Scholes(σ) = mark by **bisection** between 0.01 % and 500 % (80 halvings, far more
  precise than any quote). It's slower than Newton's method but it can't diverge on illiquid
  strikes. If the mark is below intrinsic value no σ fits, and Yahoo's IV is used and labelled.
* **Intrinsic** = max(S − K, 0) for calls and max(K − S, 0) for puts. **Time value (extrinsic)** = mark − intrinsic.

## Volatility (`analysis/volatility.py`)

* **Realized volatility (RV/HV)** = standard deviation of daily log returns ln(Cₜ/Cₜ₋₁) over the window
  × √252.
* **ATM IV** = IV at S, interpolated linearly between neighbouring strikes, averaged over call and put.
* **Current IV** (summary) = ATM IV of the listed expiry closest to 30 DTE.
* **25-delta skew** = IV interpolated at put delta −0.25 minus IV at call delta +0.25, in vol points.
* **IV Rank** = (IV − 52-week low) / (52-week high − 52-week low) × 100, clamped 0–100.
  **IV percentile** = % of days in the past year with IV below today's.
* **IV − RV30** shows how much more movement options are pricing than the stock has recently shown.

## Probabilities (Analyze → Probabilities)

These are risk-neutral Black-Scholes probabilities at the contract's IV, evaluated at expiry:

* **Finish ITM**: N(d2) for a call, N(−d2) for a put.
* **Profit if long**: the same with K replaced by the **breakeven**: call K + mark, put K − mark.
* **Profit if short** = 1 − profit if long.
* **Touch strike** ≈ 2 × P(finish ITM), the standard rule of thumb, capped at 100 %.
* **Expected move** = S · IV · √T (one standard deviation).

A Monte Carlo version can be added later as a second method (see docs/02 → "Where to change things").

## P&L (`analysis/pnl.py` + `contract.js → drawPnl`)

The server sends the option's value per share on a grid of underlying prices (±3 σ, at least ±10 %):
at expiry (intrinsic), today (BS at current IV) and halfway to expiry (BS with T/2). The page computes
`P&L = (value − entry) × qty × 100 × (+1 long / −1 short)`, so changing side, quantity or entry is instant.

## Chain statistics

* **Put/Call ratio** = total put OI (or volume) ÷ total call OI (or volume) for the expiry.
* **Max pain** = the strike where option holders would collect the least at expiry:
  argmin over k of Σ OI_call·max(k − K, 0) + Σ OI_put·max(K − k, 0). It isn't shown when Yahoo reports no OI.
* **ATM straddle** = call mark + put mark at the strike nearest S.

## Implied probability distribution (`analysis/distribution.py`)

**Breeden-Litzenberger**: the market's (risk-neutral) density of the price at expiry is
`f(K) = e^(rT) · ∂²C/∂K²`. Raw prices are too noisy to differentiate twice, so:

1. Take out-of-the-money options (puts below the forward F = S·e^((r−q)T), calls above) with a bid.
2. Fit IV as a polynomial (cubic with 15+ points, else quadratic) in k = ln(K/F), weighted by √(OI + 1).
3. Reprice calls on a fine grid with the smoothed IV, differentiate twice numerically, clip negatives,
   and normalise to integrate to 1. Only the traded strike range is drawn.

The **lognormal** curve is what Black-Scholes assumes with one flat σ = ATM IV. A fatter left tail on
the market curve means crash protection is priced in. The footnote gives the median, the 16th–84th
percentile (±1σ) range and P(finish below spot).

## Timeline rules (`analysis/timeline.py`)

| Event | Shown when | Severity |
|---|---|---|
| Ex-dividend, call | before expiry | **high** if ITM and dividend > time value (early exercise likely), otherwise *consider* |
| Ex-dividend, put | before expiry | info |
| Deep ITM American put | K·(1 − e^(−rT)) > time value | **high** note |
| Earnings | before expiry | *consider* (IV crush, gap risk) |
| FOMC / CPI / jobs report | before expiry | info (dates in `calendar.py`, later months estimated) |
| Index option | always | note: European, cash-settled, AM-settlement if applicable |

Future ex-dividend dates come from Yahoo's calendar when announced. Otherwise they're **estimated** from the
median spacing of past dividends with the last amount, and labelled "(estimated)".
