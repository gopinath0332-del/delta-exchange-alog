#!/usr/bin/env python3
"""EMA + Supertrend (screenshot settings, normal candles) on oil, all timeframes. Plan fixed 2026-12-29 before any result.

DATA    OILUSD on Delta, 5m candles from 30 September 2026: a token of a US crude oil fund. CLUSDT on Binance, 5m from 1 April 2026: US
        crude itself, used because Delta's history is short. Both to 25 December 2026. Longer candles are built from the 5m ones.
RULES   As in ema_supertrend_test.py with `mine`; $1,000 a trade, 1x, warm-up 200 candles (1d on Delta is impossible: 87 candles).
COSTS   Delta's 0.02% fee for OILUSD and 0.10% slippage a side for both sources; each source's own funding.
CHOICE  A timeframe is a candidate if it has 10+ trades on CLUSDT, makes money there in both halves, and also makes money on OILUSD.
        Of the candidates, the one with the highest t on CLUSDT. If none qualifies, none is named.
        Variants 493 to 499; an earlier Donchian test on OILUSD used the same months.  Halves: split in the middle of the usable time.

Run from the repo root:  venv/bin/python scratch/ema_supertrend_oil.py     (data: scratch/fetch_oil_5m.py)
"""

import sys

sys.argv = [sys.argv[0], "mine"]
sys.path.insert(0, "scratch")
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

import ema_supertrend_test as m

base = m.base
base.SIDE_COST, m.FEE = 0.0002 + 0.0010, 0.0002
ROOT, END = Path("../backtest-data"), int(pd.Timestamp("2026-12-26").timestamp())
TFS = {"5m": 300, "15m": 900, "30m": 1800, "1h": 3600, "2h": 7200, "4h": 14400, "1d": 86400}
SOURCES = ("OILUSD Delta", "CLUSDT Binance")


def load(source):
    if source.startswith("OIL"):
        d = pd.read_csv(ROOT / "crypto-futures/delta_crypto_data_5M_from_2024/OILUSD_5m.csv")
        f = pd.read_csv(ROOT / "crypto-futures/delta_funding_1H_from_2024/OILUSD_1h.csv").set_index("time").funding_rate_pct_8h / 800
        d["usd"], d["funding"] = d.volume * d.close * 0.1, (d.time // 3600 * 3600).map(f).fillna(0) / 12
    else:
        d = pd.read_csv(ROOT / "crypto-futures-binance/5min/CLUSDT_5m.csv").rename(columns={"quote_volume": "usd"})
        f = pd.read_csv(ROOT / "crypto-futures-binance/funding-8h/CLUSDT_funding.csv")
        d["funding"] = d.time.map(f.assign(time=f.time // 300 * 300).set_index("time").funding_rate).fillna(0)
    d = d[(d.volume > 0).cummax() & (d.time < END)]
    assert (d.low > 0).all()
    return d


def candles(d, step):
    how = dict(open="first", high="max", low="min", close="last", usd="sum", funding="sum")
    return d.groupby(d.time // step * step).agg(how).rename_axis("time").reset_index()


def job(task):
    source, tf = task
    c = candles(load(source), TFS[tf])
    if len(c) < 260:
        return dict(source=source, tf=tf, candles=len(c)), None
    t = c.time.to_numpy()
    base.SPLIT = (t[200] + t[-1]) // 2
    found, line, _ = m.backtest(c, m.signals(c), curve=True)
    x = pd.DataFrame(found)
    out = dict(source=source, tf=tf, candles=len(c), trades=len(x))
    if not len(x):
        return out, None
    x["time"], n = t[x.entry], x.net * 1000
    late, line = x.time >= base.SPLIT, np.array(line) * 1000
    s = m.stats(source, tf, c) if len(x) > 1 else None
    out |= dict(won=(n > 0).mean(), hit=x.hit.mean(), avg=n.mean(), net=n.sum(), no_best2=n.sum() - n.nlargest(2).sum(), before_costs=x.gross.sum() * 1000, half1=n[~late].sum(), half2=n[late].sum(),
                long=n[x.side > 0].sum(), short=n[x.side < 0].sum(), fall=(np.maximum.accumulate(np.maximum(line, 0)) - line).max(), worst=n.min(), adverse=x.worst.max(), open=n[~x.closed].sum(),
                t=n.mean() / n.std() * len(n) ** 0.5 if len(x) > 2 else np.nan, beats=s["beats"] if s else np.nan, thin=s["thin"] if s else np.nan)  # fmt: skip
    return out, x.assign(source=source, tf=tf)


def main():
    d = {s: load(s) for s in SOURCES}
    a, b = (candles(d[s], 3600).set_index("time").close for s in SOURCES)
    both = pd.concat([a, b], axis=1, keys=list("ab")).dropna()
    print("OILUSD against CLUSDT, same months: change", *(f"{both[k].iloc[-1] / both[k].iloc[0] - 1:+.1%}" for k in "ab"), "correlation of 1h and 4h moves", *(f"{both[::k].pct_change().corr().iloc[0, 1]:.2f}" for k in (1, 4)))
    for s in SOURCES:
        print(s, f"daily volume ${d[s].usd.sum() / (len(d[s]) / 288):,.0f}, first {d[s].open.iloc[0]}, last {d[s].close.iloc[-1]}, high {d[s].high.max()}, low {d[s].low.min()}, funding a long paid {d[s].funding.sum():.2%}")
    with ProcessPoolExecutor(8) as pool:
        got = list(pool.map(job, [(s, tf) for s in SOURCES for tf in TFS]))
    r = pd.DataFrame([x for x, _ in got])
    pd.set_option("display.width", 260)
    print(r.round(3).to_string(index=False))
    o, k = (r[r.source == s].set_index("tf") for s in SOURCES)
    ok = k[(k.trades >= 10) & (k.half1 > 0) & (k.half2 > 0) & (o.net.reindex(k.index) > 0)]
    print("candidates:", ok.t.round(2).to_dict(), "| chosen:", ok.t.idxmax() if len(ok) else "none")
    x = pd.concat([x for _, x in got if x is not None])
    for (s, tf), g in x[x.tf.isin(["1h", "2h", "4h", "1d"])].groupby(["source", "tf"], sort=False):
        print(s, tf, [(str(pd.Timestamp(y.time, unit="s"))[5:16], "L" if y.side > 0 else "S", round(y.net * 1000)) for y in g.itertuples()])


if __name__ == "__main__":
    main()
