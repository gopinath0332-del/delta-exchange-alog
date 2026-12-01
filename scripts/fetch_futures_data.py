#!/usr/bin/env python3
"""
Fetch current-year (2026) 1h, 2h, and 4h historical candles for all live
perpetual futures on Delta Exchange and save them to:
    D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_{1H,2H,4H}\{SYMBOL}_{tf}.csv

Usage:
    python scripts/fetch_futures_data.py
    python scripts/fetch_futures_data.py --out-dir "D:/Workspace/crypto-backtest-data/Futures" --year 2026
"""

import argparse
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from pathlib import Path

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.rest_client import DeltaRestClient
from core.config import get_config
from core.logger import setup_logging


RESOLUTIONS = ["1h", "2h", "4h"]
TF_TO_SUBFOLDER = {
    "1h": "delta_crypto_data_1H",
    "2h": "delta_crypto_data_2H",
    "4h": "delta_crypto_data_4H",
}


def candles_to_df(candles: list[dict], symbol: str, resolution: str) -> pd.DataFrame:
    """Convert raw Delta candle dicts into the standard backtest CSV DataFrame."""
    df = (
        pd.DataFrame(candles)
        .drop_duplicates(subset=["time"])
        .sort_values("time")
        .reset_index(drop=True)
    )
    dt = pd.to_datetime(df["time"], unit="s", utc=True)
    return pd.DataFrame({
        "date": dt.dt.strftime("%d/%m/%Y"),
        "time": dt.dt.strftime("%H:%M:%S"),
        "symbol": symbol,
        "resolution": resolution,
        "open": df["open"],
        "high": df["high"],
        "low": df["low"],
        "close": df["close"],
        "volume": df["volume"],
    })


def fetch_symbol_all_tfs(
    client: DeltaRestClient,
    symbol: str,
    start_ts: int,
    end_ts: int,
    out_dir: Path,
) -> tuple[str, dict[str, int], list[str]]:
    """Fetch 1h, 2h, 4h candles for one symbol and write CSVs."""
    counts: dict[str, int] = {}
    errors: list[str] = []

    for res in RESOLUTIONS:
        try:
            candles = client.get_historical_candles(
                symbol, resolution=res, start=start_ts, end=end_ts
            )
            if not candles:
                counts[res] = 0
                continue

            out_df = candles_to_df(candles, symbol, res)
            tf_dir = out_dir / TF_TO_SUBFOLDER[res]
            tf_dir.mkdir(parents=True, exist_ok=True)
            out_df.to_csv(tf_dir / f"{symbol}_{res}.csv", index=False)
            counts[res] = len(out_df)
        except Exception as exc:
            counts[res] = 0
            errors.append(f"{res}: {exc}")

    return symbol, counts, errors


def main():
    parser = argparse.ArgumentParser(
        description="Fetch current-year 1h/2h/4h Delta Exchange perpetual futures data"
    )
    parser.add_argument(
        "--out-dir",
        type=str,
        default=r"D:\Workspace\crypto-backtest-data\Futures",
        help="Destination root folder",
    )
    parser.add_argument(
        "--year",
        type=int,
        default=datetime.now(timezone.utc).year,
        help="Start year (default: current UTC year)",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=4,
        help="Concurrent download workers (default: 4)",
    )
    args = parser.parse_args()

    setup_logging(log_level="WARNING")
    config = get_config()
    client = DeltaRestClient(config)
    # Public /v2/history/candles throughput: allow ~6-7 req/s; 429s still back off automatically.
    client.rate_limiter.max_requests = 400
    client.rate_limiter.time_window = 60

    out_dir = Path(args.out_dir)
    for sub in TF_TO_SUBFOLDER.values():
        (out_dir / sub).mkdir(parents=True, exist_ok=True)

    products = client.get_products(
        params={"contract_types": "perpetual_futures", "states": "live"}
    )
    symbols = sorted({p["symbol"] for p in products if p.get("symbol")})

    start_ts = int(datetime(args.year, 1, 1, 0, 0, 0, tzinfo=timezone.utc).timestamp())
    end_ts = int(time.time())

    print(
        f"Fetching {len(symbols)} live perpetual futures | "
        f"TFs: {','.join(RESOLUTIONS)} | "
        f"From {args.year}-01-01 to {datetime.fromtimestamp(end_ts, tz=timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}"
    )
    print(f"Output directory: {out_dir}")

    t0 = time.time()
    completed = 0
    saved_files = 0
    empty_tfs = 0
    failed_msgs: list[str] = []

    with ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {
            pool.submit(fetch_symbol_all_tfs, client, sym, start_ts, end_ts, out_dir): sym
            for sym in symbols
        }
        for fut in as_completed(futures):
            sym, counts, errors = fut.result()
            completed += 1
            for res, n in counts.items():
                if n > 0:
                    saved_files += 1
                else:
                    empty_tfs += 1
            for err in errors:
                failed_msgs.append(f"{sym} ({err})")

            if completed % 25 == 0 or completed == len(symbols):
                elapsed = time.time() - t0
                print(
                    f"[{completed}/{len(symbols)}] {elapsed:.1f}s | "
                    f"saved_csvs={saved_files} empty={empty_tfs} errors={len(failed_msgs)}"
                )

    elapsed = time.time() - t0
    print(
        f"\nDownload complete in {elapsed:.1f}s: "
        f"{len(symbols)} symbols, {saved_files} CSVs saved, {empty_tfs} empty, {len(failed_msgs)} errors."
    )
    if failed_msgs:
        print("Sample errors:", failed_msgs[:10])


if __name__ == "__main__":
    main()
