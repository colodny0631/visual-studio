"""End-to-end: the HTTP API on demo data, exactly as the page calls it."""


def test_meta(client):
    m = client.get("/api/meta").json()
    assert m["demo"] is True and m["strikes_each_side"] == 25


def test_page_served(client):
    r = client.get("/")
    assert r.status_code == 200 and "Options Analyzer" in r.text


def test_load_flow(client):
    d = client.get("/api/load/aapl").json()
    assert d["symbol"] == "AAPL" and d["summary"]["type"] == "EQUITY"
    s = d["summary"]
    for k in ("price", "change", "pct", "bid", "ask", "volume", "open", "high", "low", "close", "week52_low",
              "iv", "iv_rank", "skew25"):
        assert s[k] is not None, k
    ch = d["chain"]
    assert ch["expiry"] == d["menu"][0]["expiry"]
    assert len(ch["rows"]) <= 50 and ch["total_strikes"] >= len(ch["rows"])
    assert ch["distribution"]["x"] and ch["charts"]["strikes"]


def test_index_alias_and_exercise_style(client):
    d = client.get("/api/load/SPX").json()
    assert d["symbol"] == "^SPX" and d["summary"]["exercise"].startswith("European")


def test_invalid_ticker(client):
    r = client.get("/api/load/ZZZZ")
    assert r.status_code == 404 and r.json()["error"]["code"] == "invalid_ticker"


def test_change_dte_show_all_and_bad_expiry(client):
    d = client.get("/api/load/MSFT").json()
    exp = d["menu"][3]["expiry"]
    full = client.get(f"/api/chain/MSFT?expiry={exp}&show_all=true").json()
    assert full["expiry"] == exp and len(full["rows"]) == full["total_strikes"]
    assert client.get("/api/chain/MSFT?expiry=2020-01-17").status_code == 400


def test_heatmap(client):
    h = client.get("/api/heatmap/AAPL").json()
    assert len(h["grid"]["call"]) == len(h["strikes"]) and len(h["grid"]["call"][0]) == len(h["expiries"])
    cell = next(c for row in h["grid"]["put"] for c in row if c)
    assert {"c", "b", "a", "m", "mc", "oi", "v", "iv", "d"} <= set(cell)


def test_analyze_contract_and_watchlist(client):
    d = client.get("/api/load/AAPL").json()
    exp = d["menu"][-3]["expiry"]
    ch = client.get(f"/api/chain/AAPL?expiry={exp}").json()
    c = ch["rows"][len(ch["rows"]) // 2]["call"]["contract"]
    a = client.get(f"/api/contract/{c}?symbol=AAPL").json()
    assert a["contract"]["contract"] == c
    assert 0 < a["probabilities"]["itm"] < 1 and a["pnl"]["x"] and a["candles"]["1d"]
    kinds = {e["kind"] for e in a["timeline"]["events"]}
    assert {"earnings", "dividend", "expiry"} <= kinds
    assert client.post("/api/watchlist", json={"contract": c, "symbol": "AAPL"}).status_code == 200
    items = client.get("/api/watchlist").json()["items"]
    assert items[0]["contract"] == c and items[0]["mark"] is not None
    assert client.delete(f"/api/watchlist/{items[0]['id']}").json()["removed"] is True
    assert client.get("/api/contract/NOTACONTRACT").status_code == 400


def test_underlying_quote(client):
    q = client.get("/api/underlying/QQQ?period=3mo").json()
    assert q["candles"] and q["summary"]["type"] == "ETF"
