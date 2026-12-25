#!/usr/bin/env python3
"""Fetch daily candles and daily funding for all Delta perpetuals, delisted ones included.

Public endpoints only, so it does not load config/.env. Existing files are never overwritten.
Run from the repo root: venv/bin/python scratch/fetch_daily_from_2024.py
"""

import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from api.rest_client import DeltaRestClient
from core.logger import setup_logging

ROOT = Path("../backtest-data/crypto-futures")
CANDLES = ROOT / "delta_crypto_data_1D_from_2024"
FUNDING = ROOT / "delta_funding_1D_from_2024"
START, END = 1672531200, 1797552000  # 2023-01-01 to 2026-12-18 UTC; 1,447 days, under the API cap


def main() -> None:
    setup_logging(log_level="WARNING")
    client = DeltaRestClient(
        SimpleNamespace(
            base_url="https://api.india.delta.exchange",
            api_key="",
            api_secret="",
            environment="public",
            default_historical_days=30,
        )
    )
    client.rate_limiter.max_requests, client.rate_limiter.time_window = 400, 60  # as fetch_futures_data.py
    CANDLES.mkdir(exist_ok=True)
    FUNDING.mkdir(exist_ok=True)

    products = []
    for state in ("live", "expired"):
        products += client.get_products(
            params={"contract_types": "perpetual_futures", "states": state, "page_size": 1000}
        )
    pd.DataFrame(
        [
            {
                "symbol": p["symbol"],
                "state": p["state"],
                "contract_value": p["contract_value"],
                "launch_time": p["launch_time"],
                "settlement_time": p.get("settlement_time"),
                "description": p.get("description"),
                "tags": "|".join((p.get("underlying_asset") or {}).get("tags") or p.get("tags") or []),
            }
            for p in products
        ]
    ).to_csv(CANDLES / "_products.csv", index=False)

    for symbol in sorted({p["symbol"] for p in products}):
        for name, out in ((symbol, CANDLES), (f"FUNDING:{symbol}", FUNDING)):
            path = out / f"{symbol}_1d.csv"
            if path.exists():
                continue
            rows = client.get_historical_candles(name, resolution="1d", start=START, end=END)
            if not rows:
                print("no data:", name)
                continue
            df = pd.DataFrame(rows).drop_duplicates("time").sort_values("time")
            cols = ["time", "open", "high", "low", "close"] + (["volume"] if out is CANDLES else [])
            df[cols].to_csv(path, index=False)
    print("candles", len(list(CANDLES.glob("*_1d.csv"))), "funding", len(list(FUNDING.glob("*_1d.csv"))))


if __name__ == "__main__":
    main()
