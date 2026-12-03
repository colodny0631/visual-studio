"""Market hours and the macro-event calendar (no network needed).

Copied (not imported) from the DAISY terminal's ``abg/live/market_hours.py`` and
``abg/markets/calendar.py`` so the analyzer stays standalone.  When the two are connected, delete
this file and import those modules instead.

MAINTENANCE: the FOMC / CPI / jobs-report lists below are the official published schedules.  Months
not published yet are ESTIMATED (CPI ~ the 12th, jobs report = first Friday) and flagged as estimates.
Add next year's official dates here each December, or put your own events in ``data/calendar.json``:
    [{"date": "2027-01-13", "time": "08:30", "name": "CPI (inflation)"}]
"""
from __future__ import annotations

import json
import logging
from dataclasses import asdict, dataclass
from datetime import date, datetime, time, timedelta
from functools import lru_cache
from pathlib import Path
from zoneinfo import ZoneInfo

log = logging.getLogger(__name__)
NY = ZoneInfo("America/New_York")
OPEN, CLOSE = time(9, 30), time(16, 0)

def _nth_weekday(year: int, month: int, weekday: int, n: int) -> date:
    d = date(year, month, 1)
    d += timedelta(days=(weekday - d.weekday()) % 7)
    return d + timedelta(weeks=n - 1)


def _last_weekday(year: int, month: int, weekday: int) -> date:
    d = date(year + (month == 12), month % 12 + 1, 1) - timedelta(days=1)
    return d - timedelta(days=(d.weekday() - weekday) % 7)


def _easter(year: int) -> date:  # Anonymous Gregorian algorithm
    a, b, c = year % 19, year // 100, year % 100
    d, e = b // 4, b % 4
    f = (b + 8) // 25
    g = (b - f + 1) // 3
    h = (19 * a + b - d - g + 15) % 30
    i, k = c // 4, c % 4
    l = (32 + 2 * e + 2 * i - h - k) % 7
    m = (a + 11 * h + 22 * l) // 451
    month = (h + l - 7 * m + 114) // 31
    day = (h + l - 7 * m + 114) % 31 + 1
    return date(year, month, day)


def _observed(d: date, allow_saturday_shift: bool = True) -> date | None:
    if d.weekday() == 5:
        return d - timedelta(days=1) if allow_saturday_shift else None
    if d.weekday() == 6:
        return d + timedelta(days=1)
    return d


@lru_cache(maxsize=32)
def holidays(year: int) -> frozenset[date]:
    days = [
        _observed(date(year, 1, 1), allow_saturday_shift=False),
        _nth_weekday(year, 1, 0, 3),                  # MLK Day
        _nth_weekday(year, 2, 0, 3),                  # Presidents' Day
        _easter(year) - timedelta(days=2),            # Good Friday
        _last_weekday(year, 5, 0),                    # Memorial Day
        _observed(date(year, 6, 19)) if year >= 2022 else None,
        _observed(date(year, 7, 4)),
        _nth_weekday(year, 9, 0, 1),                  # Labor Day
        _nth_weekday(year, 11, 3, 4),                 # Thanksgiving
        _observed(date(year, 12, 25)),
    ]
    return frozenset(d for d in days if d)


def is_trading_day(d: date) -> bool:
    return d.weekday() < 5 and d not in holidays(d.year)


def is_market_open(now: datetime | None = None) -> bool:
    now = (now or datetime.now(NY)).astimezone(NY)
    return is_trading_day(now.date()) and OPEN <= now.time() < CLOSE


def next_open(now: datetime | None = None) -> datetime:
    now = (now or datetime.now(NY)).astimezone(NY)
    d = now.date()
    if is_trading_day(d) and now.time() < OPEN:
        return datetime.combine(d, OPEN, NY)
    d += timedelta(days=1)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return datetime.combine(d, OPEN, NY)


def now_ny() -> datetime:
    return datetime.now(NY)


def previous_trading_day(d: date) -> date:
    d -= timedelta(days=1)
    while not is_trading_day(d):
        d -= timedelta(days=1)
    return d


def current_session_day(now: datetime | None = None) -> date:
    """The trading session the latest prices belong to: today once the market has opened, otherwise
    the last trading day (e.g. Saturday -> Friday, Tuesday 8 AM -> Monday)."""
    now = (now or now_ny()).astimezone(NY)
    d = now.date()
    if is_trading_day(d) and now.time() >= OPEN:
        return d
    return previous_trading_day(d)


def session_is_closed_for_day(now: datetime | None = None) -> bool:
    """True after 16:00 ET or before the next open: prices are 'closing' prices."""
    return not is_market_open(now)


# ------------------------------------------------------------------ macro events
FOMC = [  # (first day, decision day, SEP)
    ("2026-01-27", "2026-01-28", False), ("2026-03-17", "2026-03-18", True), ("2026-04-28", "2026-04-29", False),
    ("2026-06-16", "2026-06-17", True), ("2026-07-28", "2026-07-29", False), ("2026-09-15", "2026-09-16", True),
    ("2026-10-27", "2026-10-28", False), ("2026-12-08", "2026-12-09", True),
    ("2027-01-26", "2027-01-27", False), ("2027-03-16", "2027-03-17", True), ("2027-04-27", "2027-04-28", False),
    ("2027-06-08", "2027-06-09", True), ("2027-07-27", "2027-07-28", False), ("2027-09-14", "2027-09-15", True),
    ("2027-10-26", "2027-10-27", False), ("2027-12-07", "2027-12-08", True),
]
CPI_2026 = ["2026-01-13", "2026-02-13", "2026-03-11", "2026-04-10", "2026-05-12", "2026-06-10", "2026-07-14",
            "2026-08-12", "2026-09-11", "2026-10-14", "2026-11-10", "2026-12-10"]
JOBS_2026 = ["2026-01-09", "2026-02-11", "2026-03-06", "2026-04-03", "2026-05-08", "2026-06-05", "2026-07-02",
             "2026-08-07", "2026-09-04", "2026-10-02", "2026-11-06", "2026-12-04"]


@dataclass
class Event:
    date: str                   # ISO date (New York)
    time: str | None            # "08:30" ET, None = unknown / all day
    name: str
    kind: str = "macro"         # macro | earnings | dividend | expiry
    estimated: bool = False
    detail: str = ""

    def to_dict(self) -> dict:
        return asdict(self)


def _first_friday(y: int, m: int) -> date:
    d = date(y, m, 1)
    d += timedelta(days=(4 - d.weekday()) % 7)
    return d if is_trading_day(d) else d + timedelta(days=7)


def _cpi_estimate(y: int, m: int) -> date:
    d = date(y, m, 12)
    while not is_trading_day(d):
        d += timedelta(days=1)
    return d


def macro_events(start: date, end: date, user_file: Path | None = None) -> list[Event]:
    """FOMC decisions, CPI and jobs reports between start and end (inclusive)."""
    ev: list[Event] = []
    for _first, decision, sep in FOMC:
        ev.append(Event(decision, "14:00", "FOMC rate decision",
                        detail=("with projections + " if sep else "") + "press conference 14:30 ET"))
    known_cpi = {d[:7] for d in CPI_2026}
    known_jobs = {d[:7] for d in JOBS_2026}
    ev += [Event(d, "08:30", "CPI (inflation)") for d in CPI_2026]
    ev += [Event(d, "08:30", "Jobs report (nonfarm payrolls)") for d in JOBS_2026]
    y, m = start.year, start.month
    while date(y, m, 1) <= end:
        key = f"{y:04d}-{m:02d}"
        if key not in known_cpi and y >= 2027:
            ev.append(Event(_cpi_estimate(y, m).isoformat(), "08:30", "CPI (inflation)", estimated=True))
        if key not in known_jobs and y >= 2027:
            ev.append(Event(_first_friday(y, m).isoformat(), "08:30", "Jobs report (nonfarm payrolls)", estimated=True))
        m = m + 1 if m < 12 else 1
        y = y + (m == 1)
    if user_file and user_file.exists():
        try:
            mine = [Event(**{k: v for k, v in e.items() if k in Event.__dataclass_fields__})
                    for e in json.loads(user_file.read_text())]
            names = {(e.name, e.date[:7]) for e in mine}
            ev = [e for e in ev if not (e.estimated and (e.name, e.date[:7]) in names)] + mine
        except Exception as e:  # a broken user file must not break the page
            log.warning("calendar.json ignored: %s", e)
    return sorted([e for e in ev if start.isoformat() <= e.date <= end.isoformat()], key=lambda e: (e.date, e.time or ""))
