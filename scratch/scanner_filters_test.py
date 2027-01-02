#!/usr/bin/env python3
"""Replay the daily new-coin scanner (core/coin_scanner.py) on every past listing. Plan fixed 2027-01-02 before any result.

REPLAY    Every day at 04:30 UTC (10:00 in India) for coins 7 to 30 days after the first trade, July 2024 to 25 December
          2026, on closed 2h candles, with the scanner's own formulas and config/coin_scanner.yaml. Delta keeps no old open
          interest, so that filter and the top-3 limit are left out: the real scanner fires less often than shown.
QUESTION  1. How often does each filter pass, and all together?
          2. From the first day a coin passes, 180 days of the live Donchian rules on 2h, each coin alone on $10,000
             (at $1,000 the smallest order distorts AKE). Costs, funding and volume limit included.
VERSIONS  now            all five filters as configured
          vol 10M        only the configured volume limit
          vol 500k       only $500k of 24h volume
          500k + trend   $500k, ADX 25, above or below EMA 20
          500k + rest    $500k and the other four filters as configured
          500k + day ADR as before, but the 8% range measured per day, as its name and the design note say
          6 versions: about 654 variants tried on this data. Bar: t at least 3.8.

Run from the repo root (no .env, no network):  venv/bin/python scratch/scanner_filters_test.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
from new_listings_test import line, sides  # sets UTC, no .env
from donchian_bands_test import SHOW, table
from loss_pause_test import CANDLES, DAY, END, P, batch, ct, cut, load, ts
from sip_test import simulate

import numpy as np
import pandas as pd
import ta

from backtest.candle_transform import apply_heikin_ashi

# config/coin_scanner.yaml as it was before the change of 2027-01-02
C = dict(min_24h_volume_usd=1e7, min_rvol=2.0, min_adx=25, min_adr_pct=8.0)


def days(s):
    """One row per scanner run of this coin."""
    raw = load(s)
    if not len(raw) or raw.time.iloc[0] < ts("2024-07-01"):
        return pd.DataFrame()
    first = raw.time.iloc[0]
    how = dict(time="first", open="first", high="max", low="min", close="last", volume="sum")
    df = raw[raw.time < first + 32 * DAY].groupby(raw.time // 7200).agg(how).reset_index(drop=True)
    df["time"] = df.time // 7200 * 7200
    rows = []
    for run in range(int(first) // DAY * DAY + 16200, min(int(first) + 31 * DAY, END), DAY):
        x = df[df.time + 7200 <= run].reset_index(drop=True)
        if not 7 * DAY <= run - first <= 30 * DAY or len(x) < 84 or x.time.iloc[-1] < run - DAY:
            continue
        ha = apply_heikin_ashi(x)
        price, last = x.close.iloc[-1], x[x.time >= run - DAY]
        atr = ta.volatility.average_true_range(ha.high, ha.low, ha.close, window=14).iloc[-1]
        week = x[x.time >= run - 7 * DAY]
        daily = week.groupby((run - week.time - 1) // DAY).agg(h=("high", "max"), l=("low", "min"), c=("close", "last"))
        recent = x[x.time >= run - 15 * DAY]  # for scanner_live_report.py
        avg15 = (recent.volume * recent.close).sum() * ct.get_contract_value(s) / min(15, np.ceil((run - first) / DAY))
        rows.append(dict(symbol=s, run=run, avg15=avg15, vol=(last.volume * last.close).sum() * ct.get_contract_value(s), rvol=7 * x.volume[-12:].sum() / max(x.volume[-84:].sum(), 1e-9), adx=ta.trend.ADXIndicator(ha.high, ha.low, ha.close, window=14).adx().iloc[-1], atr2h=100 * atr / price, adr=100 * ((daily.h - daily.l) / daily.c).mean(), up=ha.close.iloc[-1] > ha.close.ewm(span=20, adjust=False).mean().iloc[-1]))  # fmt: skip
    return pd.DataFrame(rows)


def main():
    with ProcessPoolExecutor(10) as pool:
        coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
        d = pd.concat(pool.map(days, coins), ignore_index=True)
        rvol, adx, up = d.rvol >= C["min_rvol"], d.adx >= C["min_adx"], d.up
        f = {"volume $10M": d.vol >= C["min_24h_volume_usd"], "volume $500k": d.vol >= 5e5, "RVOL 2": rvol, "ADX 25": adx, "2h ATR 8% (as coded)": d.atr2h >= C["min_adr_pct"], "daily range 8%": d.adr >= 8, "above EMA 20": up}  # fmt: skip
        print(f"{d.symbol.nunique()} coins, {len(d)} coin-days\nFILTER PASSES")
        for k, v in f.items():
            print(f"  {k:22}{100 * v.mean():5.1f}% of coin-days, {d[v].symbol.nunique():4} coins at least once")
        print("2h ATR %, spread:", d.atr2h.quantile([0.5, 0.9, 0.99, 1]).round(2).to_dict(), "| daily range %:", d.adr.quantile([0.1, 0.5, 0.9]).round(1).to_dict())
        v10, v5, atr, adr = f["volume $10M"], f["volume $500k"], f["2h ATR 8% (as coded)"], f["daily range 8%"]
        versions = {"now": v10 & rvol & adx & atr & up, "vol 10M": v10, "vol 500k": v5, "500k + trend": v5 & adx, "500k + rest": v5 & rvol & adx & atr & up, "500k + day ADR": v5 & rvol & adx & adr & up}  # fmt: skip
        months = (END - ts("2024-07-01")) / DAY / 30.4
        B = dict(zip(coins, pool.map(batch, [(s, "2h") for s in coins], chunksize=4)))
        for k, v in versions.items():
            start = d[v].groupby("symbol").run.min()
            print(f"\n{k}: {v.sum()} alerts on {len(start)} coins in {months:.0f} months: {' '.join(s[:-3] for s in start.index[:12])}")
            out = [simulate([b], a, END, wallet=1e4)[1] for s, a in start.items() if (b := cut(B[s], a, min(a + 180 * DAY, END)))["raw_trades"]]
            out = [t for t in out if len(t)]
            if len(out) < 2:
                continue
            t = pd.concat(out, ignore_index=True)
            t["pct"] = 100 * t.pnl / t.wallet
            line(k, t)
            print("   " + sides(t) + " | by year " + str(t.groupby(t.entry.dt.year).pct.mean().round(3).to_dict()))
            if k in ("vol 500k", "500k + day ADR"):
                print("TOP 10 (hindsight)\n" + table(t).head(10).to_string(formatters=SHOW))


if __name__ == "__main__":
    main()
