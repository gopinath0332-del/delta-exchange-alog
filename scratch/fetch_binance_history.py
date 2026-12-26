#!/usr/bin/env python3
"""Download 2020-2024 candles and funding of every Binance USDT perpetual, delisted ones included.

Public data, no key. Existing files are skipped. The parts can run at the same time ("hourly" needs
the daily files; it also writes 2h candles built from the 1h ones):
    venv/bin/python scratch/fetch_binance_history.py candles
    venv/bin/python scratch/fetch_binance_history.py hourly
    venv/bin/python scratch/fetch_binance_history.py funding
"""

import io
import re
import sys
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pandas as pd
import requests
from requests.adapters import HTTPAdapter, Retry

ROOT = Path("../backtest-data/crypto-futures-binance")
API = "https://fapi.binance.com/fapi/v1/klines"
LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision"
FILES = "https://data.binance.vision/"
START, END = 1577836800, 1735603200  # 2020-01-01 to 2024-12-31 UTC
DAY = 86400
http = requests.Session()
http.mount(
    "https://",
    HTTPAdapter(
        pool_maxsize=16, max_retries=Retry(5, backoff_factor=1, status_forcelist=[500, 502, 503])
    ),
)


def get(url, **params):
    r = http.get(url, params=params, timeout=30)
    r.raise_for_status()
    return r


def listing(prefix):
    out, marker = [], ""
    while True:
        text = get(LIST, delimiter="/", prefix=prefix, marker=marker).text
        out += re.findall(r"<(?:Prefix|Key)>(.*?)</(?:Prefix|Key)>", text)
        more = re.search(r"<NextMarker>(.*?)</NextMarker>", text)
        if not more:
            return out
        marker = more[1]


def symbols(kind):
    names = {p.rstrip("/").split("/")[-1] for p in listing(f"data/futures/um/monthly/{kind}/")}
    return sorted(n for n in names if n.endswith("USDT") and "_" not in n)


def klines(symbol, start, limit):
    r = get(
        API, symbol=symbol, interval="1d", startTime=start * 1000, endTime=END * 1000, limit=limit
    )
    if int(r.headers.get("X-MBX-USED-WEIGHT-1M", 0)) > 1800:  # the limit is 2,400 a minute
        time.sleep(61 - time.time() % 60)
    return r.json()


def archive(symbol, interval):
    rows = []
    for key in listing(f"data/futures/um/monthly/klines/{symbol}/{interval}/"):
        month = re.search(r"(\d{4})-\d{2}\.zip$", key)
        if month and 2020 <= int(month[1]) <= 2024:
            with zipfile.ZipFile(io.BytesIO(get(FILES + key).content)) as z:
                lines = z.read(z.namelist()[0]).decode().splitlines()
            rows += [x.split(",") for x in lines if x[0].isdigit()]  # some files have a header
    if not rows:
        return None
    df = pd.DataFrame([[int(r[0]) // 1000, *r[1:6], r[7]] for r in rows])
    df.columns = ["time", "open", "high", "low", "close", "volume", "quote_volume"]
    return df.drop_duplicates("time").sort_values("time")


def candles_from_archive(symbol):
    df = archive(symbol, "1d")
    if df is not None:
        df.to_csv(ROOT / "daily" / f"{symbol}_1d.csv", index=False)


def save(df, path):
    part = path.with_suffix(".part")  # an interrupted run never leaves a half-written .csv
    df.to_csv(part, index=False)
    part.rename(path)


def hourly_one(symbol):
    one, two = (ROOT / f"{n}hour" / f"{symbol}_{n}h.csv" for n in (1, 2))
    if two.exists():
        return
    df = archive(symbol, "1h")
    if df is None:
        print("no 1h archive for", symbol)
        return
    save(df, one)
    df = df.astype(float).astype({"time": int})
    agg = {"open": "first", "high": "max", "low": "min", "close": "last"}
    agg |= {"volume": "sum", "quote_volume": "sum"}
    save(df.groupby(df.time // 7200 * 7200).agg(agg).reset_index(), two)


def hourly():
    for n in (1, 2):
        (ROOT / f"{n}hour").mkdir(parents=True, exist_ok=True)
    names = sorted(p.name[: -len("_1d.csv")] for p in (ROOT / "daily").glob("*_1d.csv"))
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(hourly_one, names))
    print("1h files", len(list((ROOT / "1hour").glob("*.csv"))), "of", len(names))


def candles():
    out = ROOT / "daily"
    out.mkdir(parents=True, exist_ok=True)
    failed = []
    for s in symbols("klines"):
        path = out / f"{s}_1d.csv"
        if path.exists():
            continue
        try:
            rows = klines(s, START, 1)
            if not rows:
                failed.append(s)  # listed after 2024, or a delisted coin the API has forgotten
                continue
            start, rows = rows[0][0] // 1000, []
            while start <= END:
                page = klines(s, start, 1000)
                rows += page
                if len(page) < 1000:
                    break
                start = page[-1][0] // 1000 + DAY
        except requests.HTTPError:
            failed.append(s)  # some delisted coins exist only in the archive
            continue
        df = pd.DataFrame([[r[0] // 1000, *r[1:6], r[7]] for r in rows])
        df.columns = ["time", "open", "high", "low", "close", "volume", "quote_volume"]
        df.to_csv(path, index=False)
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(candles_from_archive, failed))
    print("candle files", len(list(out.glob("*.csv"))), "API had nothing for", len(failed))


def funding_one(symbol):
    path = ROOT / "funding-8h" / f"{symbol}_funding.csv"
    if path.exists():
        return
    parts = []
    for key in listing(f"data/futures/um/monthly/fundingRate/{symbol}/"):
        month = re.search(r"(\d{4})-\d{2}\.zip$", key)
        if month and int(month[1]) <= 2024:
            with zipfile.ZipFile(io.BytesIO(get(FILES + key).content)) as z:
                parts.append(pd.read_csv(z.open(z.namelist()[0])))
    if parts:
        df = pd.concat(parts).drop_duplicates("calc_time").sort_values("calc_time")
        df = pd.DataFrame({"time": df.calc_time // 1000, "funding_rate": df.last_funding_rate})
        df.to_csv(path, index=False)


def funding():
    (ROOT / "funding-8h").mkdir(parents=True, exist_ok=True)
    with ThreadPoolExecutor(12) as pool:
        list(pool.map(funding_one, symbols("fundingRate")))
    print("funding files", len(list((ROOT / "funding-8h").glob("*.csv"))))


if __name__ == "__main__":
    {"candles": candles, "hourly": hourly, "funding": funding}[sys.argv[1]]()
