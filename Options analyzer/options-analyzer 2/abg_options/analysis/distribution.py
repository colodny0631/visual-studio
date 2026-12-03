"""Implied probability distribution of the underlying's price at expiry.

Two curves are produced so they can be compared on one chart:

1. Market-implied (Breeden-Litzenberger, 1978)
   The second derivative of the call price with respect to strike, times e^(rT), IS the market's
   (risk-neutral) probability density:      f(K) = e^(rT) * d^2 C / dK^2
   Raw option prices are too noisy to differentiate twice, so we first smooth the volatility smile:
     a. take out-of-the-money options (puts below the forward price, calls above) - they are the most
        liquid and carry the information about each tail;
     b. fit IV as a polynomial in log-moneyness k = ln(K / F), weighted by sqrt(open interest + 1);
     c. reprice calls on a fine strike grid with Black-Scholes using that smooth IV;
     d. differentiate numerically, clip tiny negative values (noise) to 0 and rescale to integrate to 1.
   The curve is only drawn over the range of strikes that actually trade - no extrapolated tails.

2. Lognormal reference
   What Black-Scholes would assume with one flat volatility (the ATM IV).  Where the market curve has a
   fatter left tail than the lognormal one, the market is paying up for crash protection.
"""
from __future__ import annotations

import math

import numpy as np

from . import blackscholes as bs

_trapz = getattr(np, "trapezoid", None) or np.trapz


def lognormal_pdf(x: np.ndarray, F: float, sigma: float, T: float) -> np.ndarray:
    s = sigma * math.sqrt(T)
    x = np.asarray(x, dtype=float)
    return np.exp(-((np.log(x / F) + 0.5 * s * s) ** 2) / (2 * s * s)) / (x * s * math.sqrt(2 * math.pi))


def _quantile(x: np.ndarray, pdf: np.ndarray, p: float) -> float:
    cdf = np.concatenate([[0], np.cumsum((pdf[1:] + pdf[:-1]) / 2 * np.diff(x))])
    cdf /= cdf[-1]
    return float(np.interp(p, cdf, x))


def implied_distribution(chain: dict, atm_iv: float | None, points: int = 300) -> dict:
    S, T, r, q = chain["spot"], chain["T"], chain["r"], chain["q"]
    F = S * math.exp((r - q) * T)
    otm = [c for c in chain["puts"] if c["strike"] < F] + [c for c in chain["calls"] if c["strike"] >= F]
    otm = [c for c in otm if c.get("iv") and c["iv_src"] == "mark" and (c.get("bid") or 0) > 0]
    out: dict = {"forward": F, "spot": S, "x": [], "market": [], "lognormal": [], "method": None, "stats": {}}

    if len(otm) >= 6:
        K = np.array([c["strike"] for c in otm])
        iv = np.array([c["iv"] for c in otm])
        w = np.sqrt(np.array([(c.get("oi") or 0) for c in otm]) + 1.0)
        k = np.log(K / F)
        coef = np.polyfit(k, iv, 3 if len(otm) >= 15 else 2, w=w)
        grid = np.linspace(K.min(), K.max(), points)
        iv_grid = np.clip(np.polyval(coef, np.log(grid / F)), 0.01, 3.0)
        C = bs.price(S, grid, T, r, q, iv_grid, True)
        dens = np.exp(r * T) * np.gradient(np.gradient(C, grid), grid)
        dens = np.clip(dens, 0, None)
        mass = float(_trapz(dens, grid))
        if mass > 0:
            dens = dens / mass
            out.update(x=grid.tolist(), market=dens.tolist(), method="breeden-litzenberger",
                       captured=min(mass, 1.0))
            out["stats"] = {
                "mean": float(_trapz(grid * dens, grid)),
                "median": _quantile(grid, dens, 0.5),
                "p16": _quantile(grid, dens, 0.16), "p84": _quantile(grid, dens, 0.84),
                "prob_below_spot": float(_trapz(dens[grid < S], grid[grid < S])) if (grid < S).sum() > 1 else None,
            }

    if atm_iv:
        if not out["x"]:
            s = atm_iv * math.sqrt(T)
            out["x"] = np.linspace(F * math.exp(-4 * s), F * math.exp(4 * s), points).tolist()
            out["method"] = "lognormal-only"
        out["lognormal"] = lognormal_pdf(np.array(out["x"]), F, atm_iv, T).tolist()
        s = atm_iv * math.sqrt(T)
        out["stats"].setdefault("p16", F * math.exp(-0.5 * s * s - s))
        out["stats"].setdefault("p84", F * math.exp(-0.5 * s * s + s))
    return out
