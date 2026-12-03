"""Volatility measures: realized volatility, ATM IV, 25-delta skew, IV Rank / percentile.

Realized (historical) volatility, RV / HV
    standard deviation of daily log returns ln(C_t / C_t-1) over the window, x sqrt(252) to annualise.

ATM implied volatility
    the IV at the stock price, linearly interpolated between the two strikes around it, averaged over
    the call and the put.

25-delta skew
    IV of the 25-delta put minus IV of the 25-delta call (in vol points).  Positive = downside protection
    is more expensive than upside calls (normal for stocks and indexes).

IV Rank      (IV now - 52w low) / (52w high - 52w low) x 100   - where IV sits in its yearly range
IV Percentile  % of days in the past year with IV below today's
"""
from __future__ import annotations

import math

import numpy as np
import pandas as pd

TRADING_DAYS = 252


def log_returns(close: pd.Series) -> pd.Series:
    close = pd.to_numeric(close, errors="coerce").dropna()
    close = close[close > 0]
    return np.log(close / close.shift(1)).dropna()


def realized_vol(close: pd.Series, window: int) -> float | None:
    r = log_returns(close)
    if len(r) < window:
        return None
    return float(r.iloc[-window:].std(ddof=1) * math.sqrt(TRADING_DAYS))


def realized_vol_series(close: pd.Series, window: int = 30) -> pd.Series:
    return (log_returns(close).rolling(window).std(ddof=1) * math.sqrt(TRADING_DAYS)).dropna()


def _interp_at(xs: list[float], ys: list[float], x: float) -> float | None:
    pts = sorted((a, b) for a, b in zip(xs, ys) if a is not None and b is not None and np.isfinite(b))
    if len(pts) < 2:
        return pts[0][1] if pts else None
    ax, ay = np.array([p[0] for p in pts]), np.array([p[1] for p in pts])
    if x < ax[0] or x > ax[-1]:
        return None
    return float(np.interp(x, ax, ay))


def atm_iv(chain: dict) -> float | None:
    S = chain["spot"]
    vals = []
    for side in ("calls", "puts"):
        xs = chain[side]
        v = _interp_at([c["strike"] for c in xs if c["iv_src"] == "mark"],
                       [c["iv"] for c in xs if c["iv_src"] == "mark"], S)
        if v is None:   # thin chain - fall back to any IV we have
            v = _interp_at([c["strike"] for c in xs], [c["iv"] for c in xs], S)
        if v is not None:
            vals.append(v)
    return float(np.mean(vals)) if vals else None


def iv_at_delta(contracts: list[dict], target_delta: float) -> float | None:
    """IV interpolated at a given delta (e.g. +0.25 for calls, -0.25 for puts)."""
    pts = [(c["delta"], c["iv"]) for c in contracts
           if c.get("delta") is not None and c.get("iv") is not None and c["iv_src"] != "none"]
    return _interp_at([p[0] for p in pts], [p[1] for p in pts], target_delta)


def skew_25d(chain: dict) -> dict:
    put = iv_at_delta(chain["puts"], -0.25)
    call = iv_at_delta(chain["calls"], 0.25)
    return {"put_iv": put, "call_iv": call, "skew": (put - call) if put is not None and call is not None else None}


def iv_rank(current: float | None, history: list[float]) -> dict:
    h = [x for x in history if x is not None and np.isfinite(x)]
    if current is None or len(h) < 2:
        return {"rank": None, "percentile": None, "low": min(h) if h else None, "high": max(h) if h else None}
    lo, hi = min(h), max(h)
    rank = 100.0 * (current - lo) / (hi - lo) if hi > lo else 50.0
    return {"rank": float(min(max(rank, 0.0), 100.0)),
            "percentile": 100.0 * sum(x < current for x in h) / len(h), "low": lo, "high": hi}
