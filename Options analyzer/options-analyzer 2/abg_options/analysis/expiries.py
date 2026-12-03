"""Builds the DTE (days-to-expiry) dropdown from the listed expirations.

Rules (from the Options page workflow):
  1. the next 5 listed expirations,
  2. then weekly expirations out to 30 DTE - one per calendar week, the LAST listed expiry of that
     week (normally the Friday; the Thursday when Friday is a market holiday),
  3. then 45, 60 and 90 DTE,
  4. then 90 + 30k DTE (120, 150, 180, ...) out to the furthest listed expiration.

Targets in steps 3-4 rarely land exactly on a listed date, so each one SNAPS to the nearest listed
expiration (ties go to the earlier date) and the label shows both, e.g. "47 DTE · Jan 16 '27 (≈45)".
If two targets snap to the same date it appears once.
"""
from __future__ import annotations

from datetime import date


def dte(expiry: date, today: date) -> int:
    return (expiry - today).days


def _label(expiry: date, today: date, target: int | None = None) -> str:
    d = dte(expiry, today)
    text = f"{d} DTE · {expiry:%b} {expiry.day} '{expiry:%y}"
    if target is not None and target != d:
        text += f" (≈{target})"
    return text


def build_dte_menu(expirations: list[date], today: date, next_n: int = 5, weekly_until: int = 30,
                   fixed_targets: tuple[int, ...] = (45, 60, 90), step: int = 30) -> list[dict]:
    exps = sorted({e for e in expirations if e >= today})
    if not exps:
        return []
    picked: dict[date, dict] = {}

    def add(e: date, group: str, target: int | None = None) -> None:
        if e not in picked:
            picked[e] = {"expiry": e.isoformat(), "dte": dte(e, today), "group": group,
                         "target": target, "label": _label(e, today, target)}

    for e in exps[:next_n]:
        add(e, "next")

    last_in_week: dict[tuple[int, int], date] = {}
    for e in exps:
        if dte(e, today) <= weekly_until:
            last_in_week[e.isocalendar()[:2]] = e          # ascending order -> keeps the week's last date
    for e in last_in_week.values():
        add(e, "weekly")

    furthest = dte(exps[-1], today)
    targets = list(fixed_targets)
    t = fixed_targets[-1] + step
    while t <= furthest + step // 2:
        targets.append(t)
        t += step
    for t in targets:
        nearest = min(exps, key=lambda e: (abs(dte(e, today) - t), e))
        add(nearest, "target", t)

    return sorted(picked.values(), key=lambda x: x["expiry"])
