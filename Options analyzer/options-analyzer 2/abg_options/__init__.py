"""ABG Options Analyzer - standalone options analysis page for the ABG / DAISY terminal.

Layers (top to bottom):
    api/        FastAPI server + the web page (HTML/CSS/JS in api/static)
    engine.py   OptionsEngine: the one class the API calls; it glues data + analysis together
    analysis/   pure maths (Black-Scholes, volatility, DTE menu, chain table, distribution, P&L, timeline)
    data/       where numbers come from (yfinance or demo data), the cache, and the local SQLite store
    config.py   every tunable setting in one place

See docs/02-architecture.md for the full picture.
"""
__version__ = "0.1.0"
