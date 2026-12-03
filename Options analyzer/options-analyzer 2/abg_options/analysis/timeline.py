"""Timeline: dated events between today and expiry, and what they mean for the Black-Scholes numbers.

The analyzer prices every contract with Black-Scholes, a European model.  US stock and ETF options are
American (exercisable any day), so the Timeline points out the dates where that difference - or another
Black-Scholes assumption - can matter, for the analyst to weigh:

  Ex-dividend date   An American CALL holder may exercise the day before the ex-date to collect the
                     dividend.  This is likely when the dividend exceeds the call's remaining time value.
                     Then the Black-Scholes value is too low/high for long/short and shorts face assignment.
  Deep ITM put       An American PUT may be worth exercising early once the interest earned on the strike,
                     K x (1 - e^(-r x T)), exceeds its time value; Black-Scholes then UNDER-values it.
  Earnings           Black-Scholes assumes one constant volatility.  Before earnings IV carries an event
                     premium that usually collapses after the report ("IV crush"); price can gap.
  FOMC / CPI / jobs  Market-wide volatility events (information only).
  Index options      European-style and cash-settled: no early exercise, so Black-Scholes applies directly.
                     Third-Friday SPX/NDX/RUT "AM" contracts settle on that morning's opening prices.

Severity: "high" = likely changes the result, "warn" = consider it, "info" = context.
"""
from __future__ import annotations

import math
from datetime import date

import numpy as np
import pandas as pd


def project_ex_dividends(divs: pd.Series, today: date, until: date, announced: date | None = None) -> list[dict]:
    """Future ex-dividend dates: the announced one (from Yahoo's calendar) plus ESTIMATES that repeat
    the usual spacing of past dividends (median gap) with the last amount."""
    out: list[dict] = []
    if divs is None or len(divs) == 0:
        if announced and today <= announced <= until:
            out.append({"date": announced, "amount": None, "estimated": False})
        return out
    dates = [d.date() if hasattr(d, "date") else d for d in divs.index]
    amount = float(divs.iloc[-1])
    if announced and announced >= today:
        out.append({"date": announced, "amount": amount, "estimated": False})
    if len(dates) >= 2:
        gap = int(np.median(np.diff([d.toordinal() for d in dates[-8:]])))
        if 20 <= gap <= 400:                                  # monthly .. annual payers
            nxt = max(dates[-1], announced or dates[-1])
            while True:
                nxt = date.fromordinal(nxt.toordinal() + gap)
                if nxt > until:
                    break
                if nxt >= today and all(abs((nxt - o["date"]).days) > gap // 3 for o in out):
                    out.append({"date": nxt, "amount": amount, "estimated": True})
    return sorted([o for o in out if today <= o["date"] <= until], key=lambda o: o["date"])


def build_timeline(*, today: date, expiry: date, contract: dict, spot: float, r: float,
                   is_index: bool, root: str | None, earnings: list[dict], ex_dividends: list[dict],
                   macro: list[dict]) -> dict:
    kind, K = contract["kind"], contract["strike"]
    extrinsic = contract.get("extrinsic")
    T = max((expiry - today).days, 0) / 365.0
    events: list[dict] = []
    notes: list[dict] = []

    def ev(d: date, name: str, kind_: str, detail: str = "", severity: str = "info", estimated: bool = False):
        events.append({"date": d.isoformat(), "days": (d - today).days, "name": name, "kind": kind_,
                       "detail": detail, "severity": severity, "estimated": estimated})

    if is_index:
        am = root in ("SPX", "NDX", "RUT") and expiry.weekday() == 4 and 15 <= expiry.day <= 21
        notes.append({"severity": "info", "text": "European-style, cash-settled index option: it cannot be exercised "
                      "early, so Black-Scholes applies directly." + (" This is an AM-settled contract: it settles on "
                      "the expiry morning's opening prices, so the last trading day is the day before." if am else "")})
    else:
        notes.append({"severity": "info", "text": "American-style option priced with Black-Scholes (European). "
                      "Check the dated events below for early-exercise situations."})

    for e in earnings:
        if today <= e["date"] <= expiry:
            ev(e["date"], "Earnings" + (" (estimated)" if e.get("estimated") else ""), "earnings",
               "IV includes an event premium that usually collapses after the report (IV crush); Black-Scholes "
               "assumes one constant volatility, and the stock can gap past your strike.", "warn", e.get("estimated", False))

    for d in ex_dividends:
        amt = d.get("amount")
        amt_txt = f"${amt:.2f}" if amt else "dividend"
        if kind == "call":
            likely = amt is not None and extrinsic is not None and contract.get("itm") and amt > extrinsic
            if likely:
                detail = (f"Early exercise is LIKELY the day before: the {amt_txt} dividend exceeds this call's time value "
                          f"(${extrinsic:.2f}). Black-Scholes treats it as European; short calls face assignment risk.")
                sev = "high"
            else:
                detail = (f"The stock should drop by about {amt_txt} at the open. Early exercise would only pay if the "
                          "dividend exceeded the call's time value" + (f" (now ${extrinsic:.2f})." if extrinsic is not None else "."))
                sev = "warn"
        else:
            detail = f"The stock should drop by about {amt_txt}, which helps puts. Put holders rarely exercise before this date."
            sev = "info"
        ev(d["date"], "Ex-dividend" + (" (estimated)" if d.get("estimated") else ""), "dividend", detail, sev, d.get("estimated", False))

    if kind == "put" and not is_index and contract.get("itm") and extrinsic is not None and T > 0:
        carry = K * (1 - math.exp(-r * T))
        if carry > extrinsic:
            notes.append({"severity": "high", "text": f"Deep in-the-money American put: the interest on the strike until expiry "
                          f"(${carry:.2f}) exceeds its time value (${extrinsic:.2f}), so early exercise may be optimal and "
                          "Black-Scholes under-values the put."})

    for m in macro:
        d = date.fromisoformat(m["date"])
        if today <= d <= expiry:
            ev(d, m["name"] + (" (estimated)" if m.get("estimated") else ""), "macro",
               (f"{m['time']} ET. " if m.get("time") else "") + (m.get("detail") or "Market-wide volatility event."),
               "info", m.get("estimated", False))

    ev(expiry, "Expiration", "expiry", "Contract stops trading" + (" (AM settlement: the day before)." if is_index and
                                                                     root in ("SPX", "NDX", "RUT") and expiry.weekday() == 4 and 15 <= expiry.day <= 21 else "."))
    events.sort(key=lambda e: (e["date"], e["kind"] == "expiry"))
    return {"today": today.isoformat(), "expiry": expiry.isoformat(), "events": events, "notes": notes}
