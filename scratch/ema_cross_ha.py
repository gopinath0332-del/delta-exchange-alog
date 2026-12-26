#!/usr/bin/env python3
"""The live VVV rule (EMA 50/100 above EMA 200, long, no stop) on Heikin Ashi against standard candles.

Plan fixed 2026-12-26 before any result. Asked for by the user; about variants 461 to 464 on this data.
HEIKIN ASHI  All three averages and the close-above-EMA-200 check use the Heikin Ashi close, as candle_type: heikin-ashi
             would do live. Fills, lows, funding and costs stay on real prices, next open.
MAIN         VVVUSD 4h. Information only: VVV on 1h, 2h, 1d, and every Delta coin on 4h, because 15 trades of one coin
             cannot tell the two candle types apart.
REST         As ema_cross_test.py: $1,000 a trade, 1x, 0.15% a side, hourly funding, 200 candles warm-up, t bar 3.8.

Run from the repo root:  venv/bin/python scratch/ema_cross_ha.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.argv = [sys.argv[0], "50/100", "above200"]
sys.path.insert(0, ".")
import ema_cross_test as e
import numpy as np
import pandas as pd

from backtest.candle_transform import apply_heikin_ashi

base = e.base
PRODUCTS = pd.read_csv(base.DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
SIGNALS = {"standard": e.signals, "heikin": lambda c: e.signals(apply_heikin_ashi(c))}


def trades(c, kind):
    x = pd.DataFrame(base.backtest(c, SIGNALS[kind](c))[0])
    if len(x):
        t = c.time.to_numpy()
        x["entry_time"], x["exit_time"] = t[x.entry], t[x.exit]
        x["dip"] = [1 - c.low[a : b + 1].min() / p for a, b, p in zip(x.entry, x.exit, x.price)]
    return x


def stats(x, c=None, kind=None):
    net, first = x.net, x.entry_time < base.SPLIT
    row = dict(trades=len(x), win=f"{(net > 0).mean():.0%}", avg=f"{net.mean():+.2%}", total=net.sum(), before_costs=x.gross.sum(),
               funding=x.funding.sum(), no_best1=net.sum() - net.max(), no_best2=net.sum() - net.nlargest(2).sum(), before=net[first].sum(), after=net[~first].sum(),
               worst=f"{net.min():+.1%}", deepest_dip=f"{x.dip.max():.1%}", open_now=net[~x.closed].sum(),
               t=round(base.tstat(net, pd.to_datetime(x.entry_time, unit="s").dt.strftime("%Y-%m")), 2))  # fmt: skip
    if c is not None:
        done = 1000 * net.cumsum()
        row["fall"] = (np.maximum(done.cummax(), 0) - done).max() / 1000
        used, rng, w = SIGNALS[kind](c)[0][base.WARMUP :], np.random.default_rng(7), base.WARMUP
        run = lambda k: sum(y["net"] for y in base.backtest(c, [np.r_[np.zeros(w, int), np.roll(used, k)]])[0])
        row["beats_random"] = f"{np.mean([run(k) < net.sum() for k in rng.integers(20, len(used) - 19, 1000)]):.0%}"
    return {k: base.inr(1000 * v) if isinstance(v, float) and k != "t" else v for k, v in row.items()}


def job(symbol):
    d = base.load("delta", symbol, PRODUCTS.contract_value[symbol])
    if d.empty:
        return []
    c = base.resample(d, 4)
    if len(c) <= base.WARMUP + 50:
        return []
    recent = d[d.time > d.time.iloc[-1] - 90 * 86400]
    volume = recent.usd.sum() / max(1, (recent.time.iloc[-1] - recent.time.iloc[0]) / 86400)
    return [trades(c, k).assign(symbol=symbol, kind=k, volume=volume) for k in SIGNALS]


def main():
    pd.set_option("display.width", 250, "display.max_columns", 60)
    vvv, rows = base.load("delta", "VVVUSD", PRODUCTS.contract_value["VVVUSD"]), {}
    for tf, hours in base.TFS.items():
        c = base.resample(vvv, hours)
        for kind in SIGNALS:
            x = trades(c, kind)
            if len(x):
                rows[f"{tf} {kind}"] = stats(x, c, kind)
            if tf == "4h":
                day = lambda s: pd.to_datetime(s, unit="s").dt.strftime("%Y-%m-%d %H:%M")
                print(f"\nVVV 4h {kind}\n", x.assign(entry_time=day(x.entry_time), exit_time=day(x.exit_time), out=c.open[x.exit].to_numpy())[
                    ["entry_time", "exit_time", "price", "out", "net", "dip", "closed"]].round(3).to_string(index=False))  # fmt: skip
                x.to_csv(base.OUT / f"vvv_4h_{kind}.csv", index=False)
    print("\nVVV\n", pd.DataFrame(rows).to_string())
    with ProcessPoolExecutor() as pool:
        a = pd.concat([x for r in pool.map(job, PRODUCTS.index) for x in r if len(x)])
    print("\nALL COINS 4h\n", pd.DataFrame({k: stats(g) for k, g in a.groupby("kind")}).to_string())
    coin = a.pivot_table(index="symbol", columns="kind", values="net", aggfunc="sum", fill_value=0) * 1000
    gap = coin.heikin - coin.standard
    print(f"Coins {len(gap)}: Heikin Ashi better on {(gap > 0).sum()}, worse on {(gap < 0).sum()}; median gap {gap.median():+.0f}, mean {gap.mean():+.0f}, t {gap.mean() / gap.sem():.2f}")
    print("Live-type coins\n", coin.loc[["BTCUSD", "ETHUSD", "SOLUSD", "VVVUSD", "BEATUSD"]].round())
    for kind, g in a.groupby("kind"):
        s = g[(g.volume >= base.MIN_VOLUME) & g.symbol.map(PRODUCTS.state).eq("live")].groupby("symbol").net
        t = pd.DataFrame(dict(trades=s.size(), win=s.agg(lambda n: (n > 0).mean()), avg=s.mean(), profit=s.sum() * 1000, no_best2=s.agg(lambda n: n.sum() - n.nlargest(2).sum()) * 1000))
        print(f"\nTOP 10, 4h {kind} (at least {base.MIN_TRADES} trades)\n", t[t.trades >= base.MIN_TRADES].nlargest(10, "profit").round(3).to_string())


if __name__ == "__main__":
    e.self_check()
    main()
