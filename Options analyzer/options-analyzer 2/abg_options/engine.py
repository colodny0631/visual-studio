"""OptionsEngine: the single class the web API calls.

It fetches data (through the cache), runs the analysis functions and assembles the JSON each part of the
page needs.  The page's workflow maps onto these methods:

    User enters ticker            -> load(ticker)            quote summary + DTE menu + first chain
    Change DTE                    -> chain_view(sym, expiry) options table, chart data, distribution
    Heatmap                       -> heatmap(sym)            every expiry in the DTE menu at once
    Select contract -> Analyze    -> analyze(contract)       candles, P&L, Greeks, probabilities, timeline
    Select Quote                  -> underlying(sym)         price candles for the underlying
    Watchlist                     -> watchlist() / watch_add() / watch_remove()
    Auto refresh                  -> summary(sym) + chain_view(...)
"""
from __future__ import annotations

import logging
import math
from concurrent.futures import ThreadPoolExecutor
from datetime import date, datetime, timedelta, timezone

import numpy as np
import pandas as pd

from . import __version__
from .analysis import blackscholes as bs
from .analysis import calendar as cal
from .analysis.chain import (MULTIPLIER, build_chain, chain_stats, parse_contract, window, years_to_expiry)
from .analysis.distribution import implied_distribution
from .analysis.expiries import build_dte_menu
from .analysis.pnl import value_curves
from .analysis.timeline import build_timeline, project_ex_dividends
from .analysis.volatility import atm_iv, iv_rank, realized_vol, realized_vol_series, skew_25d
from .config import Settings
from .data import Store, TTLCache, make_source, normalize_symbol
from .data.yahoo import to_date
from .errors import BadRequest, DataUnavailable, InvalidTicker, NoOptions

log = logging.getLogger(__name__)
RV_WINDOWS = (10, 20, 30, 60)


def jsonable(x):
    """Recursively convert numpy / pandas / dates to plain JSON-safe values (NaN -> None)."""
    if isinstance(x, dict):
        return {k: jsonable(v) for k, v in x.items()}
    if isinstance(x, (list, tuple)):
        return [jsonable(v) for v in x]
    if isinstance(x, (np.bool_, bool)):
        return bool(x)
    if isinstance(x, (np.integer, int)) and not isinstance(x, bool):
        return int(x)
    if isinstance(x, (np.floating, float)):
        return None if math.isnan(x) or math.isinf(x) else float(x)
    if isinstance(x, (datetime, date, pd.Timestamp)):
        return x.isoformat()
    return x


def _f(x) -> float | None:
    try:
        v = float(x)
    except (TypeError, ValueError):
        return None
    return None if math.isnan(v) else v


def _candles(df: pd.DataFrame, intraday: bool) -> list[dict]:
    if df is None or df.empty:
        return []
    out = []
    for ts, row in df.iterrows():
        o, h, l, c = (_f(row.get(k)) for k in ("Open", "High", "Low", "Close"))
        if None in (o, h, l, c) or c <= 0:
            continue
        t = int(pd.Timestamp(ts).timestamp()) if intraday else pd.Timestamp(ts).strftime("%Y-%m-%d")
        out.append({"time": t, "open": o, "high": h, "low": l, "close": c, "volume": _f(row.get("Volume")) or 0})
    return out


class OptionsEngine:
    def __init__(self, settings: Settings | None = None, source=None, store: Store | None = None):
        self.s = settings or Settings.load()
        self.source = source or make_source(self.s.demo)
        self.store = store or Store(self.s.data_dir / ("demo.db" if self.s.demo else "analyzer.db"))
        self.cache = TTLCache()
        self.pool = ThreadPoolExecutor(max_workers=6, thread_name_prefix="chain")

    def close(self) -> None:
        self.pool.shutdown(wait=False, cancel_futures=True)
        self.store.close()

    # ================================================================== cached raw data
    def _quote(self, sym: str) -> dict:
        return self.cache.get_or_set(f"q:{sym}", self.s.ttl_quote, lambda: self.source.quote(sym))

    def _expirations(self, sym: str) -> list[date]:
        return self.cache.get_or_set(f"e:{sym}", self.s.ttl_slow / 4, lambda: self.source.expirations(sym))

    def _raw_chain(self, sym: str, expiry: date):
        return self.cache.get_or_set(f"c:{sym}:{expiry}", self.s.ttl_chain, lambda: self.source.chain(sym, expiry))

    def _history(self, sym: str, period: str = "1y", interval: str = "1d") -> pd.DataFrame:
        ttl = self.s.ttl_history if interval in ("1d", "1wk", "1mo") else 120
        return self.cache.get_or_set(f"h:{sym}:{period}:{interval}", ttl, lambda: self.source.history(sym, period, interval))

    def _dividends(self, sym: str) -> pd.Series:
        return self.cache.get_or_set(f"d:{sym}", self.s.ttl_slow, lambda: self.source.dividends(sym))

    def _calendar(self, sym: str) -> dict:
        return self.cache.get_or_set(f"cal:{sym}", self.s.ttl_slow, lambda: self.source.calendar(sym))

    def rate(self) -> tuple[float, str]:
        r = self.cache.get_or_set("rate", self.s.ttl_slow, self.source.risk_free_rate)
        return (r, "13-week T-bill (^IRX)") if r is not None else (self.s.fallback_rate, "fallback setting")

    def div_yield(self, sym: str, spot: float) -> float:
        """Trailing-12-month dividends / price, as a continuous yield for Black-Scholes."""
        divs = self._dividends(sym)
        if divs is None or len(divs) == 0 or not spot:
            return 0.0
        idx = pd.DatetimeIndex(divs.index)
        cutoff = pd.Timestamp(datetime.now(timezone.utc) - timedelta(days=365))
        if idx.tz is None:
            cutoff = cutoff.tz_localize(None)
        ttm = float(divs[idx >= cutoff].sum())
        return math.log(1 + ttm / spot) if ttm > 0 else 0.0

    # ================================================================== chains
    def resolve(self, raw: str) -> str:
        sym = normalize_symbol(raw)
        if not sym or len(sym) > 15:
            raise InvalidTicker("Enter a ticker, e.g. AAPL, SPY or SPX.")
        return sym

    def chain(self, sym: str, expiry: date) -> dict:
        """Processed chain (IV, Greeks, marks) for one expiry, cached like the raw chain."""
        def build():
            q = self._quote(sym)
            S = _f(q.get("regularMarketPrice"))
            if not S:
                raise DataUnavailable(f"No price for {sym}.")
            r, _ = self.rate()
            qy = self.div_yield(sym, S)
            calls, puts = self._raw_chain(sym, expiry)
            contracts = list(calls.get("contractSymbol", [])) + list(puts.get("contractSymbol", []))
            ref_day = cal.previous_trading_day(cal.current_session_day())
            prev = self.store.closing_marks([str(c) for c in contracts], ref_day)
            ch = build_chain(calls, puts, S, expiry, r, qy, prev)
            if not cal.is_market_open() and not self.s.demo:
                # market closed -> these marks are closing marks for the current session; keep them so
                # tomorrow's Mark Change can be mark - closing mark
                self.store.save_closing_marks(cal.current_session_day(),
                                              {c["contract"]: c["mark"] for c in ch["calls"] + ch["puts"]})
            return ch
        return self.cache.get_or_set(f"pc:{sym}:{expiry}", self.s.ttl_chain, build)

    def _expiry_near(self, sym: str, target_dte: int) -> date:
        today = cal.now_ny().date()
        exps = [e for e in self._expirations(sym) if e >= today]
        if not exps:
            raise NoOptions(f"{sym} has no listed options.")
        return min(exps, key=lambda e: (abs((e - today).days - target_dte), e))

    # ================================================================== quote summary
    def summary(self, sym: str) -> dict:
        q = self._quote(sym)
        now = cal.now_ny()
        open_ = cal.is_market_open(now)
        price = _f(q.get("regularMarketPrice"))
        state = (q.get("marketState") or "").upper()

        ext = None
        if state.startswith("PRE") and _f(q.get("preMarketPrice")):
            ext = {"label": "Pre-market", "price": _f(q["preMarketPrice"]), "change": _f(q.get("preMarketChange")),
                   "pct": _f(q.get("preMarketChangePercent"))}
        elif state in ("POST", "POSTPOST", "CLOSED") and _f(q.get("postMarketPrice")):
            ext = {"label": "After hours", "price": _f(q["postMarketPrice"]), "change": _f(q.get("postMarketChange")),
                   "pct": _f(q.get("postMarketChangePercent"))}

        quote_time = q.get("regularMarketTime")
        age_min = (now.timestamp() - float(quote_time)) / 60 if quote_time else None
        stale = bool(open_ and age_min is not None and age_min > self.s.stale_minutes)

        # --- implied volatility from the expiry nearest 30 days
        iv_block: dict = {"current": None, "expiry": None, "skew25": None}
        try:
            e30 = self._expiry_near(sym, 30)
            ch30 = self.chain(sym, e30)
            cur_iv = atm_iv(ch30)
            sk = skew_25d(ch30)
            iv_block = {"current": cur_iv, "expiry": e30.isoformat(), "dte": (e30 - now.date()).days,
                        "skew25": sk["skew"], "skew_put_iv": sk["put_iv"], "skew_call_iv": sk["call_iv"]}
            if not self.s.demo:
                self.store.save_iv(sym, cal.current_session_day(now), cur_iv, sk["skew"], e30)
        except NoOptions:
            raise
        except Exception as e:                      # the quote still shows if the IV part fails
            log.warning("IV block for %s failed: %s", sym, e)

        # --- IV history: real snapshots if we have enough, otherwise realized-vol stand-in
        hist = self.store.iv_history(sym, now.date() - timedelta(days=365))
        prev_day = cal.previous_trading_day(cal.current_session_day(now)).isoformat()
        prev_row = next((h for h in reversed(hist) if h["day"] <= prev_day), None)
        iv_change = (iv_block["current"] - prev_row["atm_iv"]) if (iv_block["current"] is not None and prev_row
                                                                     and prev_row["day"] == prev_day) else None
        close = self._history(sym, "1y", "1d")["Close"]
        rv = {f"rv{w}": realized_vol(close, w) for w in RV_WINDOWS}
        if len(hist) >= self.s.iv_history_min_days:
            rank = iv_rank(iv_block["current"], [h["atm_iv"] for h in hist])
            rank_src = f"IV snapshots ({len(hist)} days)"
        else:
            hv = realized_vol_series(close, 30)
            rank = iv_rank(iv_block["current"], hv.tolist())
            rank_src = (f"HV30 stand-in: only {len(hist)} of {self.s.iv_history_min_days} days of IV history "
                        "saved so far")

        r, r_src = self.rate()
        qt = (q.get("quoteType") or "").upper()
        return jsonable({
            "symbol": sym, "name": q.get("longName") or q.get("shortName") or sym, "type": qt,
            "exercise": "European (cash-settled)" if qt == "INDEX" else "American",
            "price": price, "change": _f(q.get("regularMarketChange")), "pct": _f(q.get("regularMarketChangePercent")),
            "ext": ext, "bid": _f(q.get("bid")) or None, "ask": _f(q.get("ask")) or None,
            "volume": _f(q.get("regularMarketVolume")),
            "open": _f(q.get("regularMarketOpen")), "high": _f(q.get("regularMarketDayHigh")),
            "low": _f(q.get("regularMarketDayLow")),
            "close": price if not open_ else _f(q.get("regularMarketPreviousClose")),
            "close_label": "Close" if not open_ else "Prev close",
            "week52_low": _f(q.get("fiftyTwoWeekLow")), "week52_high": _f(q.get("fiftyTwoWeekHigh")),
            "iv": iv_block["current"], "iv_expiry": iv_block.get("expiry"), "iv_dte": iv_block.get("dte"),
            "iv_change": iv_change, "iv_rank": rank["rank"], "iv_percentile": rank["percentile"],
            "iv52_low": rank["low"], "iv52_high": rank["high"], "iv_rank_source": rank_src,
            "iv_history_days": len(hist),
            "skew25": iv_block.get("skew25"), "skew_put_iv": iv_block.get("skew_put_iv"),
            "skew_call_iv": iv_block.get("skew_call_iv"),
            **rv, "rate": r, "rate_source": r_src, "div_yield": self.div_yield(sym, price or 0),
            "market": {"open": open_, "state": state or None, "quote_time": quote_time,
                       "age_minutes": age_min, "stale": stale, "session_day": cal.current_session_day(now)},
            "source": self.source.name,
        })

    # ================================================================== page entry points
    def load(self, raw: str) -> dict:
        sym = self.resolve(raw)
        self._quote(sym)                                    # raises InvalidTicker early
        exps = self._expirations(sym)
        if not exps:
            raise NoOptions(f"{sym} has no listed options on Yahoo Finance.")
        today = cal.now_ny().date()
        menu = build_dte_menu(exps, today)
        if not menu:
            raise NoOptions(f"{sym} has no unexpired options.")
        first = date.fromisoformat(menu[0]["expiry"])
        return {"symbol": sym, "summary": self.summary(sym), "menu": menu,
                "all_expirations": [e.isoformat() for e in exps if e >= today],
                "chain": self.chain_view(sym, first)}

    def chain_view(self, sym: str, expiry: date, show_all: bool = False) -> dict:
        if expiry not in self._expirations(sym):
            raise BadRequest(f"{expiry} is not a listed expiration for {sym}.")
        ch = self.chain(sym, expiry)
        a_iv = atm_iv(ch)
        rows = ch["rows"] if show_all else window(ch["rows"], ch["spot"], self.s.strikes_each_side)
        chart_rows = window(ch["rows"], ch["spot"], self.s.strikes_each_side)
        return jsonable({
            "symbol": sym, "expiry": ch["expiry"], "dte": (expiry - cal.now_ny().date()).days, "T": ch["T"],
            "spot": ch["spot"], "rate": ch["r"], "div_yield": ch["q"], "root": ch["root"],
            "atm_strike": ch["atm_strike"], "rows": rows, "total_strikes": len(ch["rows"]), "show_all": show_all,
            "stats": chain_stats(ch, a_iv), "skew": skew_25d(ch),
            "charts": {"strikes": [r["strike"] for r in chart_rows],
                       "call_oi": [(r["call"] or {}).get("oi") for r in chart_rows],
                       "put_oi": [(r["put"] or {}).get("oi") for r in chart_rows],
                       "call_volume": [(r["call"] or {}).get("volume") for r in chart_rows],
                       "put_volume": [(r["put"] or {}).get("volume") for r in chart_rows],
                       "call_iv": [(r["call"] or {}).get("iv") for r in chart_rows],
                       "put_iv": [(r["put"] or {}).get("iv") for r in chart_rows]},
            "distribution": implied_distribution(ch, a_iv),
        })

    def heatmap(self, sym: str) -> dict:
        today = cal.now_ny().date()
        menu = build_dte_menu(self._expirations(sym), today)
        exps = [date.fromisoformat(m["expiry"]) for m in menu]
        chains = list(self.pool.map(lambda e: self._safe_chain(sym, e), exps))
        first = next((c for c in chains if c), None)
        if not first:
            raise DataUnavailable(f"No chains could be loaded for {sym}.")
        band = window(first["rows"], first["spot"], self.s.strikes_each_side)
        lo, hi = band[0]["strike"], band[-1]["strike"]
        strikes = sorted({r["strike"] for c in chains if c for r in c["rows"] if lo <= r["strike"] <= hi})

        def cell(x):
            if not x:
                return None
            return {"c": x["contract"], "b": x["bid"], "a": x["ask"], "m": x["mark"], "mc": x["mark_change"],
                    "mcs": x["mark_change_src"], "oi": x["oi"], "v": x["volume"], "iv": x["iv"], "d": x["delta"]}

        grid = {"call": [], "put": []}
        for k in strikes:
            for side in ("call", "put"):
                row = []
                for c in chains:
                    hit = next((r for r in c["rows"] if r["strike"] == k), None) if c else None
                    row.append(cell(hit[side]) if hit else None)
                grid[side].append(row)
        return jsonable({"symbol": sym, "spot": first["spot"], "strikes": strikes, "expiries": menu,
                         "loaded": [c is not None for c in chains], "grid": grid})

    def _safe_chain(self, sym: str, e: date):
        try:
            return self.chain(sym, e)
        except Exception as ex:
            log.warning("heatmap: %s %s failed: %s", sym, e, ex)
            return None

    def analyze(self, contract: str, sym: str | None = None) -> dict:
        try:
            info = parse_contract(contract)
        except ValueError as e:
            raise BadRequest(str(e)) from e
        sym = self.resolve(sym or info["root"])
        expiry = info["expiry"]
        ch = self.chain(sym, expiry)
        c = next((x for x in ch["calls"] + ch["puts"] if x["contract"] == contract.upper()), None)
        if not c:
            raise BadRequest(f"{contract} is not in the {expiry} chain for {sym} (expired or delisted?).")
        summ = self.summary(sym)
        S, T, r, q = ch["spot"], ch["T"], ch["r"], ch["q"]
        is_call = c["kind"] == "call"
        K, iv, mark = c["strike"], c["iv"], c["mark"]
        today = cal.now_ny().date()

        probs = {}
        if iv:
            probs = {
                "itm": float(bs.prob_itm(S, K, T, r, q, iv, is_call)),
                "otm": 1 - float(bs.prob_itm(S, K, T, r, q, iv, is_call)),
                "profit_long": float(bs.prob_profit(S, K, T, r, q, iv, is_call, mark or 0, True)),
                "profit_short": float(bs.prob_profit(S, K, T, r, q, iv, is_call, mark or 0, False)),
                # rule of thumb: chance of touching the strike before expiry ~ 2 x chance of finishing past it
                "touch": min(1.0, 2 * float(bs.prob_itm(S, K, T, r, q, iv, is_call))) if not c["itm"] else 1.0,
                "expected_move": S * iv * math.sqrt(T),
                "model": "Black-Scholes, risk-neutral, at the contract's IV",
            }
        breakeven = (K + mark) if is_call else (K - mark) if mark is not None else None

        def hist(period, interval, intraday):
            try:
                return _candles(self._history(contract.upper(), period, interval), intraday)
            except Exception as e:
                log.info("contract candles %s %s: %s", contract, interval, e)
                return []

        daily = hist("max", "1d", False)
        underlying_daily = []
        if daily:
            try:
                first = daily[0]["time"]
                underlying_daily = [{"time": c["time"], "value": c["close"]}
                                    for c in _candles(self._history(sym, "5y", "1d"), False) if c["time"] >= first]
            except Exception as e:
                log.info("underlying overlay for %s: %s", sym, e)

        # --- timeline inputs
        calendar = self._calendar(sym) if summ["type"] != "INDEX" else {}
        earnings = [{"date": d, "estimated": False} for d in
                    (to_date(x) for x in (calendar.get("Earnings Date") or [])) if d]
        qd = self._quote(sym)
        if not earnings and qd.get("earningsTimestampStart"):
            d = to_date(qd["earningsTimestampStart"])
            if d:
                earnings.append({"date": d, "estimated": bool(qd.get("isEarningsDateEstimate"))})
        exdiv = project_ex_dividends(self._dividends(sym) if summ["type"] != "INDEX" else None, today, expiry,
                                     to_date(calendar.get("Ex-Dividend Date")))
        macro = [e.to_dict() for e in cal.macro_events(today, expiry, self.s.data_dir / "calendar.json")]
        timeline = build_timeline(today=today, expiry=expiry, contract=c, spot=S, r=r,
                                  is_index=summ["type"] == "INDEX", root=ch["root"], earnings=earnings,
                                  ex_dividends=exdiv, macro=macro)

        return jsonable({
            "contract": c, "symbol": sym, "expiry": expiry.isoformat(), "dte": (expiry - today).days, "T": T,
            "spot": S, "rate": r, "div_yield": q, "multiplier": MULTIPLIER, "root": ch["root"],
            "summary": summ,
            "details": {"breakeven": breakeven, "spread": (c["ask"] - c["bid"]) if c["ask"] and c["bid"] is not None else None,
                        "spread_pct": ((c["ask"] - c["bid"]) / mark * 100) if mark and c["ask"] and c["bid"] is not None else None,
                        "moneyness": (S / K - 1) * 100 if is_call else (K / S - 1) * 100,
                        "notional": S * MULTIPLIER, "premium_per_contract": (mark or 0) * MULTIPLIER},
            "iv_summary": {"contract_iv": iv, "iv_src": c["iv_src"], "atm_iv_expiry": atm_iv(ch),
                           "atm_iv_30d": summ["iv"], "iv_rank": summ["iv_rank"], "iv_rank_source": summ["iv_rank_source"],
                           "iv_minus_rv30": (iv - summ["rv30"]) if iv is not None and summ.get("rv30") is not None else None},
            "realized": {f"rv{w}": summ.get(f"rv{w}") for w in RV_WINDOWS},
            "probabilities": probs,
            "pnl": value_curves(S, K, T, r, q, iv, is_call),
            # Daily candles go back to the contract's first trade ("max").  Yahoo keeps only about one
            # session of INTRADAY history for option contracts, so hourly / 15-minute show the latest session.
            "candles": {"1d": daily, "1h": hist("1mo", "1h", True), "15m": hist("5d", "15m", True)},
            "underlying_daily": underlying_daily,
            "timeline": timeline,
        })

    def underlying(self, sym: str, period: str = "6mo", interval: str = "1d") -> dict:
        sym = self.resolve(sym)
        intraday = interval not in ("1d", "1wk", "1mo")
        return {"symbol": sym, "summary": self.summary(sym),
                "candles": _candles(self._history(sym, period, interval), intraday)}

    # ================================================================== watchlist
    def watch_add(self, contract: str, sym: str | None = None, notes: str | None = None) -> dict:
        try:
            info = parse_contract(contract)
        except ValueError as e:
            raise BadRequest(str(e)) from e
        sym = self.resolve(sym or info["root"])
        mark = None
        try:
            ch = self.chain(sym, info["expiry"])
            mark = next((x["mark"] for x in ch["calls"] + ch["puts"] if x["contract"] == contract.upper()), None)
        except Exception as e:
            log.info("watch_add price lookup failed: %s", e)
        wid = self.store.watch_add(contract.upper(), sym, info["kind"], info["strike"], info["expiry"].isoformat(), mark, notes)
        return {"id": wid}

    def watch_remove(self, wid: int) -> bool:
        return self.store.watch_remove(wid)

    def watchlist(self) -> dict:
        items = self.store.watchlist()
        today = cal.now_ny().date()
        groups = {(i["symbol"], i["expiry"]) for i in items if i["expiry"] >= today.isoformat()}
        marks: dict[str, dict] = {}
        for (sym, exp), ch in zip(groups, self.pool.map(lambda g: self._safe_chain(g[0], date.fromisoformat(g[1])), groups)):
            if ch:
                for x in ch["calls"] + ch["puts"]:
                    marks[x["contract"]] = {**x, "spot": ch["spot"]}
        out = []
        for i in items:
            live = marks.get(i["contract"])
            expired = i["expiry"] < today.isoformat()
            out.append({**i, "dte": (date.fromisoformat(i["expiry"]) - today).days, "expired": expired,
                        "live": live, "mark": live["mark"] if live else None,
                        "change_since_added": (live["mark"] - i["added_mark"]) if live and live["mark"] is not None
                        and i["added_mark"] is not None else None})
        return jsonable({"items": out})

    def meta(self) -> dict:
        return {"version": __version__, "demo": self.s.demo, "source": self.source.name,
                "refresh_seconds": self.s.refresh_seconds, "strikes_each_side": self.s.strikes_each_side,
                "market": {"open": cal.is_market_open(), "session_day": cal.current_session_day().isoformat()}}
