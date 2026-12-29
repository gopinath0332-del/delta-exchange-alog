#!/usr/bin/env python3
"""Download 5-minute oil candles to ../backtest-data: OILUSD (Delta) and CLUSDT (Binance, US crude), with Binance's funding.

Public data, no keys. Adds nothing to a file that already exists.  Run from the repo root:  venv/bin/python scratch/fetch_oil_5m.py
"""

import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests

ROOT, NOW = Path("../backtest-data"), int(time.time()) // 300 * 300


def get(url, **params):
    for wait in (2, 5, 15, 0):
        r = requests.get(url, params=params, timeout=30)
        if r.ok:
            return r.json()
        time.sleep(wait)
    r.raise_for_status()


def delta():
    rows, end = [], NOW - 1
    while page := get("https://api.india.delta.exchange/v2/history/candles", symbol="OILUSD", resolution="5m", start=1790640000, end=end)["result"]:
        rows, end = rows + page, min(x["time"] for x in page) - 1  # newest first, at most 4,000
    return pd.DataFrame(rows)[["time", "open", "high", "low", "close", "volume"]]


def binance():
    def page(start):
        return get("https://fapi.binance.com/fapi/v1/klines", symbol="CLUSDT", interval="5m", startTime=start * 1000, limit=1000)

    with ThreadPoolExecutor(4) as pool:
        rows = [x for p in pool.map(page, range(1775001600, NOW, 300000)) for x in p]  # from 1 April 2026
    d = pd.DataFrame(rows).iloc[:, [0, 1, 2, 3, 4, 5, 7]].astype(float)
    d.columns = ["time", "open", "high", "low", "close", "volume", "quote_volume"]
    return d.assign(time=(d.time // 1000).astype(int))


def funding():
    rows, start = [], 1775001600000
    while page := get("https://fapi.binance.com/fapi/v1/fundingRate", symbol="CLUSDT", startTime=start, limit=1000):
        rows, start = rows + page, page[-1]["fundingTime"] + 1
    d = pd.DataFrame(rows)
    return pd.DataFrame(dict(time=d.fundingTime // 1000, funding_rate=d.fundingRate.astype(float)))


for path, fetch in (("crypto-futures/delta_crypto_data_5M_from_2024/OILUSD_5m.csv", delta), ("crypto-futures-binance/5min/CLUSDT_5m.csv", binance), ("crypto-futures-binance/funding-8h/CLUSDT_funding.csv", funding)):
    if (ROOT / path).exists():
        print("exists:", path)
        continue
    d = fetch().drop_duplicates("time").sort_values("time")
    d = d[d.time < NOW]  # closed candles only
    (ROOT / path).parent.mkdir(exist_ok=True)
    d.to_csv(ROOT / path, index=False)
    print(path, len(d), pd.Timestamp(d.time.iloc[0], unit="s"), pd.Timestamp(d.time.iloc[-1], unit="s"), "steps", d.time.diff().value_counts().head(4).to_dict())
