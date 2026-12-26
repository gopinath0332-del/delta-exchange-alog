#!/usr/bin/env python3
"""Hourly candles and funding of every Delta perpetual since listing, delisted contracts included.

Public endpoints only: does not load config/.env. Files are extended, never rewritten shorter; a new
file starts from the rows already in delta_crypto_data_1H / delta_funding_1H, so only missing hours
are requested. Only finished hours before today's 00:00 UTC are kept. Run from the repo root:
    venv/bin/python scripts/fetch_hourly_history.py
"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pandas as pd

from api.rest_client import DeltaRestClient
from core.logger import setup_logging

ROOT = Path("../backtest-data/crypto-futures")
CANDLES, FUNDING = ROOT / "delta_crypto_data_1H_from_2024", ROOT / "delta_funding_1H_from_2024"
HOUR, WINDOW = 3600, 1900 * 3600  # one request returns at most 2,000 rows
PRICE_COLS = ["open", "high", "low", "close", "volume"]


def request(client, symbol: str, start: int, end: int) -> list:
    """Rows with start <= time <= end. Failures raise after 5 tries, so no gap is ever silent."""
    params = {"resolution": "1h", "symbol": symbol, "start": start, "end": end}
    for attempt in range(5):
        try:
            return client._make_direct_request("/v2/history/candles", params=params)["result"] or []
        except Exception:
            if attempt == 4:
                raise
            time.sleep(5 * (attempt + 1))


def fetch(client, symbol: str, start: int, end: int, funding: bool) -> pd.DataFrame:
    rows = []
    for a in range(start, end + 1, WINDOW):
        rows += request(
            client, f"FUNDING:{symbol}" if funding else symbol, a, min(a + WINDOW - HOUR, end)
        )
    df = pd.DataFrame(rows, columns=["time", *PRICE_COLS])
    if funding:
        df = df.rename(columns={"close": "funding_rate_pct_8h"})[["time", "funding_rate_pct_8h"]]
    return df[(df.time >= start) & (df.time <= end)]


def seed(symbol: str, funding: bool) -> pd.DataFrame:
    """Rows of the older folders. Their last row may be an unfinished hour, so it is dropped."""
    if funding:
        path = ROOT / "delta_funding_1H" / f"{symbol}_funding_1h.csv"
        return pd.read_csv(path).iloc[:-1] if path.exists() else pd.DataFrame()
    path = ROOT / "delta_crypto_data_1H" / f"{symbol}_1h.csv"
    if not path.exists():
        return pd.DataFrame()
    d = pd.read_csv(path)
    stamp = pd.to_datetime(d.date + " " + d.time, format="%d/%m/%Y %H:%M:%S", utc=True)
    d["time"] = (stamp - pd.Timestamp(0, tz="UTC")) // pd.Timedelta(seconds=1)
    return d[["time", *PRICE_COLS]].iloc[:-1]


def update(client, product: dict, end: int, funding: bool) -> tuple:
    """Bring one file up to date. Returns (symbol, rows reused, rows added, overlap mismatches)."""
    symbol = product["symbol"]
    path = (FUNDING if funding else CANDLES) / f"{symbol}_1h.csv"
    stamp = lambda key: int(pd.Timestamp(product[key]).timestamp()) // HOUR * HOUR
    start = stamp("launch_time")
    if product.get("settlement_time"):
        end = min(end, stamp("settlement_time"))
    is_new = not path.exists()
    old = seed(symbol, funding) if is_new else pd.read_csv(path)
    if old.empty:
        parts, bad = [fetch(client, symbol, start, end, funding)], 0
    else:
        first, last = int(old.time.min()), int(old.time.max())
        if not is_new and last >= end:
            return symbol, len(old), 0, 0
        # 24 hours are requested again at each side to check the reused rows against the API
        head = fetch(client, symbol, start, first + 23 * HOUR, funding) if is_new else old.iloc[:0]
        tail = fetch(client, symbol, last - 23 * HOUR, end, funding)
        both = (
            pd.concat([head, tail])
            .drop_duplicates("time")
            .merge(old, on="time", suffixes=("", "_old"))
        )
        col = "funding_rate_pct_8h" if funding else "close"
        bad = int(((both[col] - both[col + "_old"]).abs() > 1e-9 * both[col].abs() + 1e-12).sum())
        parts = [old, head, tail]
    df = (
        pd.concat([p for p in parts if len(p)] or parts).drop_duplicates("time").sort_values("time")
    )
    df = df[(df.time >= start) & (df.time <= end)]
    if len(df):
        part = path.with_suffix(".part")
        df.to_csv(part, index=False)
        part.rename(path)
    return symbol, len(old), len(df) - len(old), bad


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--end", default=None, help="UTC date; hours before its 00:00 are kept (default: today)"
    )
    args = parser.parse_args()
    setup_logging(log_level="ERROR")
    client = DeltaRestClient(
        SimpleNamespace(
            base_url="https://api.india.delta.exchange",
            api_key="",
            api_secret="",
            environment="public",
            default_historical_days=30,
        )
    )
    client.rate_limiter.max_requests, client.rate_limiter.time_window = (
        400,
        60,
    )  # as fetch_futures_data.py
    today = pd.Timestamp.now(tz="UTC").normalize()
    end_day = min(pd.Timestamp(args.end, tz="UTC"), today) if args.end else today
    end = int(end_day.timestamp()) - HOUR

    products = []
    for state in ("live", "expired"):
        products += client.get_products(
            params={"contract_types": "perpetual_futures", "states": state, "page_size": 1000}
        )
    products = [p for p in products if pd.Timestamp(p["launch_time"]).timestamp() < end]
    for folder in (CANDLES, FUNDING):
        folder.mkdir(exist_ok=True)
    keep = ["symbol", "state", "contract_value", "launch_time", "settlement_time", "description"]
    keep += ["taker_commission_rate"]
    table = pd.DataFrame([{k: p.get(k) for k in keep} for p in products])
    table["quote"] = [p["quoting_asset"]["symbol"] for p in products]
    # contracts that vanish from the API later stay in the list
    path = CANDLES / "_products.csv"
    if path.exists():
        before = pd.read_csv(path)
        table = pd.concat([table, before[~before.symbol.isin(table.symbol)]])
    table.to_csv(path, index=False)

    for funding in (False, True):
        with ThreadPoolExecutor(6) as pool:
            done = list(pool.map(lambda p: update(client, p, end, funding), products))
        added = pd.DataFrame(done, columns=["symbol", "reused", "added", "mismatch"])
        print(
            "funding" if funding else "candles",
            added[["reused", "added", "mismatch"]].sum().to_dict(),
        )
        print("  mismatching:", added[added.mismatch > 0].set_index("symbol").mismatch.to_dict())


if __name__ == "__main__":
    main()
