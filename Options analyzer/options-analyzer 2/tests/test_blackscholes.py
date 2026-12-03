"""Black-Scholes maths checked against textbook reference values (Hull, Options Futures & Other Derivatives)."""
import math

import numpy as np
import pytest

from abg_options.analysis import blackscholes as bs


def test_reference_prices():
    # S=100, K=100, T=1, r=5%, sigma=20%, no dividends: call 10.4506, put 5.5735
    assert bs.price(100, 100, 1, 0.05, 0, 0.2, True) == pytest.approx(10.4506, abs=1e-4)
    assert bs.price(100, 100, 1, 0.05, 0, 0.2, False) == pytest.approx(5.5735, abs=1e-4)
    # Hull example 15.6: S=42, K=40, r=10%, sigma=20%, T=0.5 -> call 4.76, put 0.81
    assert bs.price(42, 40, 0.5, 0.10, 0, 0.2, True) == pytest.approx(4.76, abs=0.01)
    assert bs.price(42, 40, 0.5, 0.10, 0, 0.2, False) == pytest.approx(0.81, abs=0.01)


def test_put_call_parity_with_dividends():
    S, K, T, r, q, v = 250.0, 260.0, 0.4, 0.04, 0.015, 0.3
    c = bs.price(S, K, T, r, q, v, True)
    p = bs.price(S, K, T, r, q, v, False)
    assert c - p == pytest.approx(S * math.exp(-q * T) - K * math.exp(-r * T), abs=1e-9)


def test_greeks_reference_and_finite_differences():
    g = bs.greeks(100, 100, 1, 0.05, 0, 0.2, True)
    assert g["delta"] == pytest.approx(0.6368, abs=1e-4)
    assert g["gamma"] == pytest.approx(0.01876, abs=1e-5)
    h = 0.01
    up = bs.price(100 + h, 100, 1, 0.05, 0, 0.2, True)
    dn = bs.price(100 - h, 100, 1, 0.05, 0, 0.2, True)
    assert g["delta"] == pytest.approx((up - dn) / (2 * h), abs=1e-5)
    vega_fd = bs.price(100, 100, 1, 0.05, 0, 0.21, True) - bs.price(100, 100, 1, 0.05, 0, 0.2, True)
    assert g["vega"] == pytest.approx(vega_fd, rel=0.02)                     # per 1 vol point
    theta_fd = bs.price(100, 100, 1 - 1 / 365, 0.05, 0, 0.2, True) - bs.price(100, 100, 1, 0.05, 0, 0.2, True)
    assert g["theta"] == pytest.approx(theta_fd, rel=0.02)                   # per calendar day
    pg = bs.greeks(100, 100, 1, 0.05, 0, 0.2, False)
    assert pg["delta"] == pytest.approx(g["delta"] - 1, abs=1e-9)


def test_implied_vol_round_trip():
    K = np.array([80, 90, 100, 110, 120.0])
    for is_call in (True, False):
        prices = bs.price(100, K, 0.25, 0.04, 0.01, 0.35, is_call)
        iv = bs.implied_vol(prices, 100, K, 0.25, 0.04, 0.01, is_call)
        assert np.allclose(iv, 0.35, atol=1e-6)


def test_implied_vol_rejects_impossible_prices():
    assert np.isnan(bs.implied_vol(1.0, 100, 80, 0.5, 0.0, 0.0, True))     # below intrinsic (20)
    assert np.isnan(bs.implied_vol(0.0, 100, 100, 0.5, 0.0, 0.0, True))


def test_probabilities():
    p_itm = bs.prob_itm(100, 100, 1, 0.05, 0, 0.2, True)
    _, d2 = bs.d1_d2(100, 100, 1, 0.05, 0, 0.2)
    assert p_itm == pytest.approx(bs.N(d2))
    assert bs.prob_itm(100, 100, 1, 0.05, 0, 0.2, False) == pytest.approx(1 - p_itm)
    # paying a premium moves the breakeven out, so P(profit) < P(ITM); long + short = 1
    pl = bs.prob_profit(100, 100, 1, 0.05, 0, 0.2, True, 10.45, True)
    ps = bs.prob_profit(100, 100, 1, 0.05, 0, 0.2, True, 10.45, False)
    assert pl < p_itm and pl + ps == pytest.approx(1)
