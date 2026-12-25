#!/usr/bin/env python3
"""Momentum rule of relative_strength_test.py, unchanged, on Binance history. Plan fixed 2026-12-26
before any price was downloaded.

RULE      simulate() with its defaults: 28-day return, 7-day hold, top 40 by volume, 20% each side,
          0.15% per side plus actual funding. No parameter may change after seeing the result.
DATA      Every USDT perpetual Binance ever listed, delisted ones included. Left out: index contracts
          and the USDC stablecoin. Only up to 27 May 2024, the day before the Delta test starts, so
          the two tests share no day.
MARKS     The same five, t >= 2.4 included. "Both periods" = first and second half of the traded days.
VERDICT   All five pass: the rule is confirmed as a paper-trade candidate. Otherwise it is rejected.
Look-back, hold and delay variants are printed for information only.

Run from the repo root: venv/bin/python scratch/momentum_binance_test.py
"""

from pathlib import Path

import numpy as np
import pandas as pd

import relative_strength_test as rst

ROOT = Path("../backtest-data/crypto-futures-binance")
END = pd.Timestamp("2024-05-27")
LEFT_OUT = {"DEFIUSDT", "BTCDOMUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT", "USDCUSDT"}


def load():
    close, usd, fund = {}, {}, {}
    for path in sorted((ROOT / "daily").glob("*_1d.csv")):
        s = path.name[: -len("_1d.csv")]
        if s in LEFT_OUT:
            continue
        d = pd.read_csv(path)
        d.index = pd.to_datetime(d.time, unit="s")
        close[s], usd[s] = d.close, d.quote_volume
        fpath = ROOT / "funding-8h" / f"{s}_funding.csv"
        if fpath.exists():
            f = pd.read_csv(fpath)
            fund[s] = f.funding_rate.groupby(pd.to_datetime(f.time, unit="s").dt.floor("D")).sum()
    close = pd.DataFrame(close).sort_index()[:END].dropna(axis=1, how="all")
    return (
        close,
        pd.DataFrame(usd).reindex_like(close).fillna(0),
        pd.DataFrame(fund).reindex_like(close),
    )


def main():
    data = load()
    rst.self_check(data)
    days = rst.simulate(data)[0].index
    rst.SPLIT = days[len(days) // 2]
    print(f'Read "unseen" as first half and "reused" as second half; split {rst.SPLIT.date()}')
    held = (data[1] > 0).sum(axis=1)
    print("coins trading:", held.resample("YS").last().to_dict())
    print(
        "coins without funding data:", sorted(set(data[0]) - set(data[2].dropna(axis=1, how="all")))
    )
    rst.report(data, "momentum")

    net = sum(x[0] for x in rst.simulate(data)[:3])
    print("\nby year, % of capital", (net.resample("YS").sum() * 100).round(1).to_dict())
    print("worst days", (net.nsmallest(4) * 100).round(1).to_dict())
    print("\nINFORMATION ONLY, net % a year")
    for look in (7, 14, 28, 56):
        for hold in (3, 7, 14):
            print(look, hold, rst.yearly(sum(x[0] for x in rst.simulate(data, look, hold)[:3])))
    print("one day late", rst.yearly(sum(x[0] for x in rst.simulate(data, delay=1)[:3])))


if __name__ == "__main__":
    main()
