#!/usr/bin/env python3
"""Fetch hourly funding-rate history (FUNDING:<SYMBOL>) for the multi_coin donchian_channel coins.

Saves ../backtest-data/crypto-futures/delta_funding_1H/<SYMBOL>_funding_1h.csv
(time, funding_rate_pct_8h) for backtest/market_costs.py. Public endpoint; run from the repo root:
    venv/bin/python scripts/fetch_funding_data.py
"""

import sys
import time
from datetime import datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from api.rest_client import DeltaRestClient
from core.config import get_config
from core.logger import setup_logging

OUT_DIR = Path("../backtest-data/crypto-futures/delta_funding_1H")
START = datetime(2025, 9, 1, tzinfo=timezone.utc)
WINDOW_SEC = 60 * 86400  # 1,440 hourly rows per request, under the API cap


def main() -> None:
    setup_logging(log_level="WARNING")
    config = get_config()
    client = DeltaRestClient(config)
    coins = config.settings["multi_coin"]["donchian_channel"]["symbols"]
    symbols = [c if isinstance(c, str) else c["symbol"] for c in coins]
    OUT_DIR.mkdir(parents=True, exist_ok=True)

    start, end = int(START.timestamp()), int(time.time())
    for sym in symbols:
        rows = []
        for a in range(start, end, WINDOW_SEC):
            rows += client.get_historical_candles(
                f"FUNDING:{sym}", resolution="1h", start=a, end=min(a + WINDOW_SEC, end)
            )
        if not rows:
            print(f"{sym}: no funding history")
            continue
        df = pd.DataFrame(rows).drop_duplicates("time").sort_values("time")
        pd.DataFrame({"time": df["time"], "funding_rate_pct_8h": df["close"]}).to_csv(
            OUT_DIR / f"{sym}_funding_1h.csv", index=False
        )
        first = datetime.fromtimestamp(df["time"].min(), timezone.utc).date()
        last = datetime.fromtimestamp(df["time"].max(), timezone.utc).date()
        print(f"{sym}: {len(df)} hours, {first} to {last}")


if __name__ == "__main__":
    main()
