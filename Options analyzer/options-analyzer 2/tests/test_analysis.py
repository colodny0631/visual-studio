"""DTE menu, chain building, volatility measures, implied distribution and timeline rules."""
import math
from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from abg_options.analysis import blackscholes as bs
from abg_options.analysis.chain import build_chain, max_pain, parse_contract, window
from abg_options.analysis.distribution import implied_distribution
from abg_options.analysis.expiries import build_dte_menu
from abg_options.analysis.timeline import build_timeline, project_ex_dividends
from abg_options.analysis.volatility import atm_iv, iv_rank, realized_vol, skew_25d
from abg_options.data.demo import DemoSource

TODAY = date(2026, 12, 1)   # a Tuesday


def test_dte_menu_rules():
    exps = [TODAY + timedelta(days=d) for d in (1, 2, 3, 6, 7, 8, 9, 10, 17, 24, 31, 38, 46, 59, 80, 108, 199, 381)]
    menu = build_dte_menu(exps, TODAY)
    dtes = [m["dte"] for m in menu]
    assert dtes[:5] == [1, 2, 3, 6, 7]                                   # next five listed
    assert 10 in dtes and 24 in dtes and 9 not in dtes                    # weekly = last expiry of each week
    assert 31 not in dtes                                                 # >30 and not nearest to a target
    assert 46 in dtes and 59 in dtes and 80 in dtes                       # 45 / 60 / 90 snapped
    assert 108 in dtes and 199 in dtes and 381 in dtes                    # 120 / 180-210 / 360-390 snapped
    assert dtes == sorted(dtes) and len(set(dtes)) == len(dtes)
    lab = next(m for m in menu if m["dte"] == 46)["label"]
    assert "(≈45)" in lab and "46 DTE" in lab


def test_parse_contract():
    c = parse_contract("SPXW261218P07400000")
    assert c == {"root": "SPXW", "expiry": date(2026, 12, 18), "kind": "put", "strike": 7400.0}
    with pytest.raises(ValueError):
        parse_contract("AAPL")


def _demo_chain(symbol="AAPL", expiry=None):
    src = DemoSource(today=TODAY)
    expiry = expiry or src.expirations(symbol)[4]
    calls, puts = src.chain(symbol, expiry)
    S = src.quote(symbol)["regularMarketPrice"]
    return build_chain(calls, puts, S, expiry, 0.04, 0.0, now=pd.Timestamp(TODAY).to_pydatetime())


def test_chain_marks_intrinsic_and_iv():
    ch = _demo_chain()
    for c in ch["calls"]:
        if c["bid"] and c["ask"]:
            assert c["mark"] == pytest.approx((c["bid"] + c["ask"]) / 2)
        assert c["intrinsic"] == pytest.approx(max(ch["spot"] - c["strike"], 0))
    near = [c for c in ch["calls"] if abs(c["strike"] / ch["spot"] - 1) < 0.1]
    assert all(c["iv_src"] == "mark" and 0.05 < c["iv"] < 1.5 for c in near)
    assert all(c["mark_change_src"] == "last" for c in ch["calls"])        # no stored closing marks


def test_chain_uses_closing_marks_for_change():
    ch0 = _demo_chain()
    c0 = ch0["calls"][10]
    src = DemoSource(today=TODAY)
    calls, puts = src.chain("AAPL", date.fromisoformat(ch0["expiry"]))
    ch = build_chain(calls, puts, ch0["spot"], date.fromisoformat(ch0["expiry"]), 0.04, 0.0,
                     prev_marks={c0["contract"]: c0["mark"] - 0.5})
    c = next(x for x in ch["calls"] if x["contract"] == c0["contract"])
    assert c["mark_change_src"] == "mark" and c["mark_change"] == pytest.approx(0.5)


def test_window_and_max_pain():
    ch = _demo_chain()
    w = window(ch["rows"], ch["spot"], 5)
    assert len(w) == 10 and sum(r["strike"] < ch["spot"] for r in w) == 5
    rows = [{"strike": k, "call": {"oi": 0}, "put": {"oi": 0}} for k in (90, 100, 110)]
    rows[1]["put"]["oi"] = 100; rows[1]["call"]["oi"] = 100     # holders collect nothing only if it pins 100
    assert max_pain(rows) == 100


def test_realized_vol_and_iv_rank():
    rng = np.random.default_rng(1)
    close = pd.Series(100 * np.exp(np.cumsum(rng.normal(0, 0.02, 400))))
    assert realized_vol(close, 252) == pytest.approx(0.02 * math.sqrt(252), rel=0.12)
    assert realized_vol(pd.Series([100.0] * 50), 20) == 0
    r = iv_rank(0.30, [0.20, 0.25, 0.40])
    assert r["rank"] == pytest.approx(50) and r["percentile"] == pytest.approx(200 / 3)


def test_atm_iv_and_skew_on_demo_smile():
    ch = _demo_chain()
    a = atm_iv(ch)
    assert 0.1 < a < 0.8
    assert skew_25d(ch)["skew"] > 0                                       # demo smile has downside skew


def test_breeden_litzenberger_on_flat_vol_matches_lognormal():
    S, T, r, sigma = 100.0, 0.25, 0.03, 0.25
    strikes = np.arange(60, 150, 1.0)
    rows, calls, puts = [], [], []
    for K in strikes:
        for is_call, lst in ((True, calls), (False, puts)):
            p = float(bs.price(S, K, T, r, 0, sigma, is_call))
            lst.append({"strike": K, "iv": sigma, "iv_src": "mark", "bid": max(p - 0.01, 0.01), "oi": 100, "mark": p})
    dist = implied_distribution({"spot": S, "T": T, "r": r, "q": 0.0, "calls": calls, "puts": puts}, sigma)
    x, m, ln = np.array(dist["x"]), np.array(dist["market"]), np.array(dist["lognormal"])
    assert dist["method"] == "breeden-litzenberger"
    assert np.abs(m - ln).max() < 0.002                                    # flat smile -> lognormal
    assert dist["stats"]["mean"] == pytest.approx(S * math.exp(r * T), rel=0.005)  # mean = forward


def test_ex_dividend_projection():
    divs = pd.Series([0.25, 0.25, 0.25, 0.25],
                     index=pd.to_datetime(["2026-02-10", "2026-05-11", "2026-08-10", "2026-11-09"]))
    out = project_ex_dividends(divs, TODAY, date(2027, 6, 30))
    assert [o["date"].month for o in out] == [2, 5] and all(o["estimated"] for o in out)


def _contract(**kw):
    base = {"kind": "call", "strike": 100.0, "itm": True, "extrinsic": 0.20, "mark": 10.2}
    return {**base, **kw}


def test_timeline_flags_early_exercise_before_ex_dividend():
    t = build_timeline(today=TODAY, expiry=date(2027, 1, 15), contract=_contract(), spot=110, r=0.04,
                       is_index=False, root="XYZ", earnings=[{"date": date(2026, 12, 10)}],
                       ex_dividends=[{"date": date(2026, 12, 20), "amount": 0.5, "estimated": False}], macro=[])
    ex = next(e for e in t["events"] if e["kind"] == "dividend")
    assert ex["severity"] == "high" and "LIKELY" in ex["detail"]
    assert any(e["kind"] == "earnings" and e["severity"] == "warn" for e in t["events"])
    assert t["events"][-1]["kind"] == "expiry"


def test_timeline_deep_itm_put_and_index():
    t = build_timeline(today=TODAY, expiry=date(2027, 12, 17), contract=_contract(kind="put", strike=200, extrinsic=0.5),
                       spot=150, r=0.05, is_index=False, root="XYZ", earnings=[], ex_dividends=[], macro=[])
    assert any(n["severity"] == "high" and "early exercise" in n["text"] for n in t["notes"])
    t = build_timeline(today=TODAY, expiry=date(2026, 12, 18), contract=_contract(), spot=110, r=0.04,
                       is_index=True, root="SPX", earnings=[], ex_dividends=[], macro=[])
    assert "European" in t["notes"][0]["text"] and "AM-settled" in t["notes"][0]["text"]
