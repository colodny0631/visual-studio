"""Turns one raw yfinance chain (calls + puts DataFrames) into the options table.

For every contract it works out:
    mark        midpoint of bid and ask ((bid + ask) / 2); falls back to the last price if there is no ask
    mark_change mark minus the previous session's closing mark (from the local store), or - until such a
                snapshot exists - Yahoo's change in the LAST TRADED price.  ``mark_change_src`` says which.
    iv          solved from the MARK with Black-Scholes (analysis/blackscholes.implied_vol).  Yahoo's own
                impliedVolatility column is computed differently and is often stale on thin strikes, so
                it's used only when the mark can't be solved (``iv_src`` = "yahoo").
    greeks      delta, gamma, theta, vega, rho at that IV
    intrinsic   call: max(S - K, 0); put: max(K - S, 0).  extrinsic = mark - intrinsic (time value)

The table is "classic": one row per strike with the call on the left and the put on the right.
"""
from __future__ import annotations

import math
import re
from datetime import date, datetime, time

import numpy as np
import pandas as pd

from . import blackscholes as bs
from .calendar import NY

OCC = re.compile(r"^(?P<root>[A-Z0-9.]+?)(?P<ymd>\d{6})(?P<cp>[CP])(?P<strike>\d{8})$")
MULTIPLIER = 100   # standard US equity/index option: 1 contract = 100 x the underlying


def parse_contract(symbol: str) -> dict:
    """'AAPL261218C00350000' -> {'root': 'AAPL', 'expiry': date(2026,12,18), 'kind': 'call', 'strike': 350.0}"""
    m = OCC.match((symbol or "").strip().upper())
    if not m:
        raise ValueError(f"'{symbol}' is not an OCC option symbol (ROOT + YYMMDD + C/P + strike x 1000)")
    return {"root": m["root"], "expiry": datetime.strptime(m["ymd"], "%y%m%d").date(),
            "kind": "call" if m["cp"] == "C" else "put", "strike": int(m["strike"]) / 1000.0}


def years_to_expiry(expiry: date, now: datetime | None = None) -> float:
    """Calendar time from now until 4:00 PM New York on the expiry date, in years (365-day year).

    Note: AM-settled index options (third-Friday SPX/NDX/RUT) actually settle on that morning's
    opening prices, ~6.5 hours earlier.  The difference only matters in the last day or two.
    """
    now = (now or datetime.now(NY)).astimezone(NY)
    end = datetime.combine(expiry, time(16, 0), NY)
    return max((end - now).total_seconds(), 60.0) / (365.0 * 86400.0)


def _num(df: pd.DataFrame, col: str) -> np.ndarray:
    if col not in df:
        return np.full(len(df), np.nan)
    return pd.to_numeric(df[col], errors="coerce").to_numpy(dtype=float)


def mark_of(bid: np.ndarray, ask: np.ndarray, last: np.ndarray) -> np.ndarray:
    has_quote = np.nan_to_num(ask) > 0
    mid = (np.nan_to_num(bid) + np.nan_to_num(ask)) / 2.0
    return np.where(has_quote, mid, last)


def _clean(x):
    """numpy -> plain Python, NaN/inf -> None (JSON has no NaN)."""
    if x is None:
        return None
    if isinstance(x, str):
        return str(x)
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer,)):
        return int(x)
    try:
        f = float(x)
    except (TypeError, ValueError):
        return x
    return None if math.isnan(f) or math.isinf(f) else f


def side_contracts(df: pd.DataFrame, is_call: bool, S: float, T: float, r: float, q: float,
                   prev_marks: dict[str, float] | None = None) -> list[dict]:
    if df is None or df.empty:
        return []
    prev_marks = prev_marks or {}
    K = _num(df, "strike")
    bid, ask, last = _num(df, "bid"), _num(df, "ask"), _num(df, "lastPrice")
    mark = mark_of(bid, ask, last)
    iv = bs.implied_vol(mark, S, K, T, r, q, is_call)
    yahoo_iv = _num(df, "impliedVolatility")
    iv_src = np.where(np.isfinite(iv), "mark", np.where(yahoo_iv > 0.001, "yahoo", "none"))
    iv = np.where(np.isfinite(iv), iv, np.where(yahoo_iv > 0.001, yahoo_iv, np.nan))
    g = bs.greeks(S, K, T, r, q, np.nan_to_num(iv, nan=0.3), is_call)
    for k in g:                                           # no IV -> no Greeks
        g[k] = np.where(np.isfinite(iv), g[k], np.nan)
    intrinsic = np.maximum(S - K, 0) if is_call else np.maximum(K - S, 0)
    yahoo_change = _num(df, "change")
    out = []
    for i, sym in enumerate(df["contractSymbol"].astype(str)):
        prev = prev_marks.get(sym)
        if prev is not None and np.isfinite(mark[i]):
            chg, chg_src = mark[i] - prev, "mark"
            chg_pct = chg / prev * 100 if prev else None
        else:
            chg, chg_src = yahoo_change[i], "last"
            base = last[i] - yahoo_change[i]
            chg_pct = yahoo_change[i] / base * 100 if base and np.isfinite(base) and base > 0 else None
        out.append({k: _clean(v) for k, v in {
            "contract": sym, "kind": "call" if is_call else "put", "strike": K[i],
            "bid": bid[i], "ask": ask[i], "last": last[i], "mark": mark[i],
            "mark_change": chg, "mark_change_pct": chg_pct, "mark_change_src": chg_src,
            "volume": _num(df, "volume")[i], "oi": _num(df, "openInterest")[i],
            "intrinsic": intrinsic[i], "extrinsic": mark[i] - intrinsic[i] if np.isfinite(mark[i]) else None,
            "iv": iv[i], "iv_src": iv_src[i], "itm": bool(intrinsic[i] > 0),
            "delta": g["delta"][i], "gamma": g["gamma"][i], "theta": g["theta"][i],
            "vega": g["vega"][i], "rho": g["rho"][i],
        }.items()})
    return out


def build_chain(calls: pd.DataFrame, puts: pd.DataFrame, S: float, expiry: date, r: float, q: float,
                prev_marks: dict[str, float] | None = None, now: datetime | None = None) -> dict:
    T = years_to_expiry(expiry, now)
    c = side_contracts(calls, True, S, T, r, q, prev_marks)
    p = side_contracts(puts, False, S, T, r, q, prev_marks)
    by_strike: dict[float, dict] = {}
    for x in c:
        by_strike.setdefault(x["strike"], {"strike": x["strike"], "call": None, "put": None})["call"] = x
    for x in p:
        by_strike.setdefault(x["strike"], {"strike": x["strike"], "call": None, "put": None})["put"] = x
    rows = [by_strike[k] for k in sorted(by_strike)]
    atm = min(rows, key=lambda row: abs(row["strike"] - S))["strike"] if rows else None
    root = None
    for df in (calls, puts):
        if df is not None and not df.empty and "root" in df:
            root = str(df["root"].iloc[0])
    return {"expiry": expiry.isoformat(), "T": T, "spot": S, "r": r, "q": q, "root": root,
            "atm_strike": atm, "rows": rows, "calls": c, "puts": p}


def window(rows: list[dict], spot: float, each_side: int) -> list[dict]:
    """The ``each_side`` strikes below the spot price and the ``each_side`` at/above it."""
    below = [r for r in rows if r["strike"] < spot]
    above = [r for r in rows if r["strike"] >= spot]
    return below[-each_side:] + above[:each_side]


def max_pain(rows: list[dict]) -> float | None:
    """Strike at which option HOLDERS would collect the least at expiry (sum of intrinsic x OI)."""
    strikes = np.array([r["strike"] for r in rows], dtype=float)
    if len(strikes) == 0:
        return None
    coi = np.array([(r["call"] or {}).get("oi") or 0 for r in rows], dtype=float)
    poi = np.array([(r["put"] or {}).get("oi") or 0 for r in rows], dtype=float)
    if coi.sum() == 0 or poi.sum() == 0:       # Yahoo sometimes reports no open interest (e.g. new SPXW dailies)
        return None
    pay = [(np.maximum(s - strikes, 0) * coi).sum() + (np.maximum(strikes - s, 0) * poi).sum() for s in strikes]
    return float(strikes[int(np.argmin(pay))])


def chain_stats(chain: dict, atm_iv: float | None) -> dict:
    calls, puts = chain["calls"], chain["puts"]
    tot = lambda xs, k: float(sum((x.get(k) or 0) for x in xs))
    c_oi, p_oi, c_v, p_v = tot(calls, "oi"), tot(puts, "oi"), tot(calls, "volume"), tot(puts, "volume")
    S, T = chain["spot"], chain["T"]
    atm_row = next((r for r in chain["rows"] if r["strike"] == chain["atm_strike"]), None)
    straddle = None
    if atm_row and atm_row["call"] and atm_row["put"] and atm_row["call"]["mark"] is not None and atm_row["put"]["mark"] is not None:
        straddle = atm_row["call"]["mark"] + atm_row["put"]["mark"]
    return {
        "call_oi": c_oi, "put_oi": p_oi, "call_volume": c_v, "put_volume": p_v,
        "pc_oi": p_oi / c_oi if c_oi else None, "pc_volume": p_v / c_v if c_v else None,
        "max_pain": max_pain(chain["rows"]), "atm_iv": atm_iv,
        # 1-standard-deviation move implied by ATM IV:  S x IV x sqrt(T)
        "expected_move": S * atm_iv * math.sqrt(T) if atm_iv else None,
        "straddle": straddle,
    }
