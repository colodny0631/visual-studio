"""Black-Scholes-Merton pricing, Greeks, implied volatility and probabilities.

One model is used for every underlying (stocks, ETFs and indexes).  It is a *European* model: it
assumes the option can only be exercised at expiry.  US stock and ETF options are American (they can
be exercised early), which matters mainly around ex-dividend dates and for deep in-the-money puts.
The Timeline (analysis/timeline.py) flags exactly those situations so the analyst can judge them.

Inputs (all functions accept numbers or numpy arrays and work element-wise):
    S      spot price of the underlying
    K      strike
    T      time to expiry in YEARS (calendar days / 365)
    r      risk-free rate, decimal (0.042 = 4.2 %), continuously compounded
    q      dividend yield, decimal
    sigma  volatility, decimal (0.25 = 25 %)
    is_call  True for calls, False for puts

Units of the Greeks (what most platforms show):
    delta  change in option price per $1 move in the underlying
    gamma  change in delta per $1 move
    theta  change in option price per CALENDAR DAY (negative = time decay)
    vega   change in option price per 1 volatility POINT (sigma + 0.01)
    rho    change in option price per 1 % rate move (r + 0.01)
"""
from __future__ import annotations

import math

import numpy as np

try:
    from scipy.special import ndtr as _ndtr            # fast, accurate normal CDF
except Exception:  # pragma: no cover - scipy is optional
    _erf = np.vectorize(math.erf, otypes=[float])

    def _ndtr(x):
        return 0.5 * (1.0 + _erf(np.asarray(x, dtype=float) / math.sqrt(2.0)))

MIN_T = 1.0 / (365 * 24 * 60)     # one minute - avoids dividing by zero on expiry day
MIN_SIGMA = 1e-4


def N(x):
    """Standard normal cumulative distribution."""
    return _ndtr(x)


def n(x):
    """Standard normal density."""
    x = np.asarray(x, dtype=float)
    return np.exp(-0.5 * x * x) / math.sqrt(2 * math.pi)


def _prep(S, K, T, sigma):
    S = np.asarray(S, dtype=float)
    K = np.asarray(K, dtype=float)
    T = np.maximum(np.asarray(T, dtype=float), MIN_T)
    sigma = np.maximum(np.asarray(sigma, dtype=float), MIN_SIGMA)
    return S, K, T, sigma


def d1_d2(S, K, T, r, q, sigma):
    S, K, T, sigma = _prep(S, K, T, sigma)
    vol_t = sigma * np.sqrt(T)
    d1 = (np.log(S / K) + (r - q + 0.5 * sigma * sigma) * T) / vol_t
    return d1, d1 - vol_t


def price(S, K, T, r, q, sigma, is_call):
    """Theoretical option price."""
    S, K, T, sigma = _prep(S, K, T, sigma)
    d1, d2 = d1_d2(S, K, T, r, q, sigma)
    df_q, df_r = np.exp(-q * T), np.exp(-r * T)
    call = S * df_q * N(d1) - K * df_r * N(d2)
    put = K * df_r * N(-d2) - S * df_q * N(-d1)
    return np.where(is_call, call, put)


def greeks(S, K, T, r, q, sigma, is_call) -> dict[str, np.ndarray]:
    S, K, T, sigma = _prep(S, K, T, sigma)
    d1, d2 = d1_d2(S, K, T, r, q, sigma)
    df_q, df_r, sq = np.exp(-q * T), np.exp(-r * T), np.sqrt(T)
    pdf = n(d1)
    gamma = df_q * pdf / (S * sigma * sq)
    vega = S * df_q * pdf * sq / 100.0
    decay = -S * df_q * pdf * sigma / (2 * sq)
    theta_c = (decay - r * K * df_r * N(d2) + q * S * df_q * N(d1)) / 365.0
    theta_p = (decay + r * K * df_r * N(-d2) - q * S * df_q * N(-d1)) / 365.0
    return {
        "delta": np.where(is_call, df_q * N(d1), -df_q * N(-d1)),
        "gamma": gamma,
        "theta": np.where(is_call, theta_c, theta_p),
        "vega": vega,
        "rho": np.where(is_call, K * T * df_r * N(d2), -K * T * df_r * N(-d2)) / 100.0,
    }


def implied_vol(target, S, K, T, r, q, is_call, lo=1e-4, hi=5.0, iters=80):
    """Volatility that makes the model price equal ``target`` (vectorised bisection).

    Bisection is slower than Newton's method but never diverges, which matters on illiquid strikes.
    Returns NaN where no volatility fits (price below intrinsic value, or zero/absent price).
    """
    target = np.asarray(target, dtype=float)
    S, K, T, _ = _prep(S, K, T, 0.2)
    shape = np.broadcast(target, S, K, T, np.asarray(is_call)).shape
    a = np.full(shape, lo)
    b = np.full(shape, hi)
    p_lo = price(S, K, T, r, q, a, is_call)
    p_hi = price(S, K, T, r, q, b, is_call)
    ok = np.isfinite(target) & (target > 0) & (target >= p_lo - 1e-9) & (target <= p_hi)
    for _ in range(iters):
        mid = 0.5 * (a + b)
        too_high = price(S, K, T, r, q, mid, is_call) > target
        b = np.where(too_high, mid, b)
        a = np.where(too_high, a, mid)
    out = 0.5 * (a + b)
    return np.where(ok, out, np.nan)


def prob_above(S, X, T, r, q, sigma):
    """Risk-neutral probability that the underlying finishes ABOVE price X at expiry: N(d2)."""
    _, d2 = d1_d2(S, X, T, r, q, sigma)
    return N(d2)


def prob_itm(S, K, T, r, q, sigma, is_call):
    """Probability the option expires in the money (call: S_T > K, put: S_T < K)."""
    p = prob_above(S, K, T, r, q, sigma)
    return np.where(is_call, p, 1.0 - p)


def prob_profit(S, K, T, r, q, sigma, is_call, premium, long=True):
    """Probability the position makes money AT EXPIRY, ignoring commissions.

    Long call profits above K + premium; long put profits below K - premium.
    A short position profits exactly when the long one doesn't.
    """
    is_call = np.asarray(is_call)
    breakeven = np.where(is_call, K + premium, np.maximum(K - premium, 1e-9))
    above = prob_above(S, breakeven, T, r, q, sigma)
    p_long = np.where(is_call, above, 1.0 - above)
    return p_long if long else 1.0 - p_long
