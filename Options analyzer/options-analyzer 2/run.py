"""Start the DAISY Options Analyzer and open it in your browser.

    python run.py              live yfinance data on http://127.0.0.1:8050
    python run.py --demo       offline synthetic data (flagged with a red banner)
    python run.py --port 9000  another port
    python run.py --no-browser don't open a browser tab

In VS Code: press F5 (or Run > Start Debugging) and pick "Options Analyzer" - see .vscode/launch.json.
Stop the server with Ctrl+C in the terminal (or the red square in VS Code).
"""
from __future__ import annotations

import argparse
import logging
import sys
import threading
import webbrowser
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))      # run from anywhere, no install needed


def main() -> None:
    from abg_options.config import Settings

    s = Settings.load()
    p = argparse.ArgumentParser(description="DAISY Options Analyzer")
    p.add_argument("--demo", action="store_true", default=s.demo, help="use offline synthetic data")
    p.add_argument("--port", type=int, default=s.port)
    p.add_argument("--host", default=s.host, help="0.0.0.0 to allow other computers on your network")
    p.add_argument("--no-browser", action="store_true", help="don't open a browser tab")
    a = p.parse_args()

    try:
        import uvicorn
        from abg_options.api.server import app
        from abg_options.engine import OptionsEngine
    except ImportError as e:
        sys.exit(f"Missing package ({e.name}). Install the requirements first:\n    pip install -r requirements.txt")

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    for noisy in ("yfinance", "peewee", "urllib3", "httpx"):
        logging.getLogger(noisy).setLevel(logging.CRITICAL)

    settings = Settings.load(demo=a.demo, port=a.port, host=a.host)
    app.state.engine = OptionsEngine(settings)
    url = f"http://{'127.0.0.1' if a.host in ('0.0.0.0', '') else a.host}:{a.port}"
    print(f"\n  DAISY Options Analyzer -> {url}   ({'DEMO data' if a.demo else 'live yfinance data'})\n"
          f"  Press Ctrl+C to stop.\n")
    if not a.no_browser and settings.open_browser:
        threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=a.host, port=a.port, log_level="warning")


if __name__ == "__main__":
    main()
