"""Profit & loss curves for one contract across a range of underlying prices.

The server returns the option's VALUE per share on a price grid at three moments:
    expiry   - intrinsic value only (the "hockey stick")
    today    - Black-Scholes value now, at the contract's current IV
    halfway  - Black-Scholes value with half the remaining time left
The page turns values into P&L for any side and size without asking the server again:
    P&L = (value - entry price) x quantity x 100 x (+1 long / -1 short)
"""
from __future__ import annotations

import math

import numpy as np

from . import blackscholes as bs


def value_curves(S: float, K: float, T: float, r: float, q: float, iv: float | None, is_call: bool,
                 points: int = 161) -> dict:
    sigma = iv if iv and iv > 0 else 0.3
    width = min(max(0.10, 3 * sigma * math.sqrt(T)), 0.9)       # +/- 3 standard deviations, at least 10 %
    lo, hi = min(S * (1 - width), K * 0.9), max(S * (1 + width), K * 1.1)
    grid = np.linspace(max(lo, 0.01), hi, points)
    expiry = np.maximum(grid - K, 0) if is_call else np.maximum(K - grid, 0)
    return {
        "x": grid.round(4).tolist(),
        "expiry": expiry.round(4).tolist(),
        "today": bs.price(grid, K, T, r, q, sigma, is_call).round(4).tolist(),
        "halfway": bs.price(grid, K, T / 2, r, q, sigma, is_call).round(4).tolist(),
        "iv_used": sigma,
    }
