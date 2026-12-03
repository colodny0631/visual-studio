"""All tunable settings in one place.

Every setting can be overridden with an environment variable named ``OPT_<NAME>`` (upper case),
e.g. ``OPT_PORT=9000`` or ``OPT_STRIKES_EACH_SIDE=30``.  You can also put them in a ``.env`` file
in the project folder (one ``NAME=value`` per line); real environment variables win over the file.
"""
from __future__ import annotations

import os
from dataclasses import dataclass, field, fields
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _load_dotenv(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    if not path.exists():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#") and "=" in line:
            k, v = line.split("=", 1)
            out[k.strip()] = v.strip().strip('"').strip("'")
    return out


@dataclass
class Settings:
    # --- server
    host: str = "127.0.0.1"
    port: int = 8050                      # the main terminal uses 8000, so both can run side by side
    open_browser: bool = True

    # --- data
    demo: bool = False                    # True = synthetic data (offline practice / presentations), clearly flagged
    data_dir: Path = field(default_factory=lambda: PROJECT_ROOT / "data")   # SQLite store lives here
    fallback_rate: float = 0.04           # risk-free rate used if the 13-week T-bill (^IRX) can't be fetched

    # --- page behaviour
    strikes_each_side: int = 25           # strikes shown above and below the stock price ("show all" ignores it)
    refresh_seconds: int = 60             # auto-refresh while the market is open (0 = off)
    stale_minutes: int = 30               # quote older than this during market hours -> "old data" banner
    iv_history_min_days: int = 20         # snapshots needed before IV Rank uses real IV history instead of HV

    # --- cache lifetimes (seconds)
    ttl_quote: int = 15
    ttl_chain: int = 30
    ttl_history: int = 600
    ttl_slow: int = 3600                  # rates, dividends, earnings calendar

    @classmethod
    def load(cls, **overrides) -> "Settings":
        env = {**_load_dotenv(PROJECT_ROOT / ".env"), **os.environ}
        s = cls()
        for f in fields(cls):
            raw = env.get("OPT_" + f.name.upper())
            if raw is None:
                continue
            cur = getattr(s, f.name)
            if isinstance(cur, bool):
                val = raw.lower() in ("1", "true", "yes", "on")
            elif isinstance(cur, int):
                val = int(raw)
            elif isinstance(cur, float):
                val = float(raw)
            elif isinstance(cur, Path):
                val = Path(raw).expanduser()
            else:
                val = raw
            setattr(s, f.name, val)
        for k, v in overrides.items():
            setattr(s, k, v)
        return s
