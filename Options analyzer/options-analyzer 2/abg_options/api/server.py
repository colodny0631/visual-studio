"""FastAPI server: the JSON API + the web page.

Run with ``python run.py`` (see the README), or ``uvicorn abg_options.api.server:app --port 8050``.
Interactive API docs: http://127.0.0.1:8050/docs

Every route is a thin wrapper around one OptionsEngine method (engine.py).  Routes are plain ``def``
functions, so FastAPI runs them on a thread pool and a slow Yahoo call never freezes the page.

Routes
    GET    /                              the page (static/index.html)
    GET    /api/meta                      version, demo flag, refresh interval, market open?
    GET    /api/load/{symbol}             quote summary + DTE menu + first chain   (user enters ticker)
    GET    /api/summary/{symbol}          quote summary only                       (auto refresh)
    GET    /api/chain/{symbol}?expiry=    options table + charts + distribution    (change DTE)
    GET    /api/heatmap/{symbol}          all DTE-menu expiries as a strike x expiry grid
    GET    /api/contract/{contract}?symbol=   Analyze view for one contract
    GET    /api/underlying/{symbol}?period=&interval=   Quote view (candles for the stock/index)
    GET    /api/watchlist                 saved contracts with live marks
    POST   /api/watchlist                 {"contract": "...", "symbol": "..."}
    DELETE /api/watchlist/{id}
"""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager
from datetime import date
from pathlib import Path
from typing import Optional   # not "str | None": FastAPI evaluates these at runtime and Python 3.9 can't

from fastapi import FastAPI, Query, Request
from fastapi.middleware.gzip import GZipMiddleware
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__
from ..config import Settings
from ..engine import OptionsEngine
from ..errors import AnalyzerError, BadRequest

log = logging.getLogger(__name__)
STATIC = Path(__file__).parent / "static"


@asynccontextmanager
async def lifespan(app: FastAPI):
    if not hasattr(app.state, "engine"):            # tests inject their own engine
        app.state.engine = OptionsEngine(Settings.load())
    try:
        yield
    finally:
        app.state.engine.close()


app = FastAPI(title="ABG Options Analyzer API", version=__version__, lifespan=lifespan,
              description="Options chain analytics on live yfinance data. Educational use - not investment advice.")
app.add_middleware(GZipMiddleware, minimum_size=1024)
app.mount("/static", StaticFiles(directory=STATIC), name="static")


def eng(request: Request) -> OptionsEngine:
    return request.app.state.engine


@app.exception_handler(AnalyzerError)
async def analyzer_error(_: Request, exc: AnalyzerError):
    return JSONResponse(status_code=exc.status, content={"error": {"code": exc.code, "message": str(exc)}})


@app.exception_handler(Exception)
async def unexpected_error(_: Request, exc: Exception):
    log.exception("unexpected error")
    return JSONResponse(status_code=500, content={"error": {"code": "internal", "message": f"{type(exc).__name__}: {exc}"}})


def _date(s: str) -> date:
    try:
        return date.fromisoformat(s)
    except ValueError as e:
        raise BadRequest(f"Bad date '{s}', expected YYYY-MM-DD.") from e


@app.get("/", include_in_schema=False)
def index():
    return FileResponse(STATIC / "index.html", headers={"Cache-Control": "no-cache"})


@app.get("/api/meta")
def meta(request: Request):
    return eng(request).meta()


@app.get("/api/load/{symbol}")
def load(symbol: str, request: Request):
    return eng(request).load(symbol)


@app.get("/api/summary/{symbol}")
def summary(symbol: str, request: Request):
    e = eng(request)
    return e.summary(e.resolve(symbol))


@app.get("/api/chain/{symbol}")
def chain(symbol: str, request: Request, expiry: str = Query(...), show_all: bool = False):
    e = eng(request)
    return e.chain_view(e.resolve(symbol), _date(expiry), show_all)


@app.get("/api/heatmap/{symbol}")
def heatmap(symbol: str, request: Request):
    e = eng(request)
    return e.heatmap(e.resolve(symbol))


@app.get("/api/contract/{contract}")
def contract(contract: str, request: Request, symbol: Optional[str] = None):
    return eng(request).analyze(contract, symbol)


@app.get("/api/underlying/{symbol}")
def underlying(symbol: str, request: Request, period: str = "6mo", interval: str = "1d"):
    allowed = {"1mo", "3mo", "6mo", "1y", "2y", "5y", "5d"}
    if period not in allowed or interval not in {"1d", "1wk", "1h", "15m", "5m"}:
        raise BadRequest("Unsupported period/interval.")
    return eng(request).underlying(symbol, period, interval)


class WatchIn(BaseModel):
    contract: str
    symbol: Optional[str] = None
    notes: Optional[str] = None


@app.get("/api/watchlist")
def watchlist(request: Request):
    return eng(request).watchlist()


@app.post("/api/watchlist")
def watch_add(body: WatchIn, request: Request):
    return eng(request).watch_add(body.contract, body.symbol, body.notes)


@app.delete("/api/watchlist/{item_id}")
def watch_remove(item_id: int, request: Request):
    return {"removed": eng(request).watch_remove(item_id)}
