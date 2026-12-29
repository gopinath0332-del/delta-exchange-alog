#!/usr/bin/env python3
"""EMA + Supertrend (screenshot settings, normal candles) with and without the 50% profit take at 5.5 ATR.

Plan fixed 2026-12-29 before any result: same entries and exits, only the half exit removed; everything else as in
ema_supertrend_test.py ($1,000 a trade, 1x, costs, funding). ENA 2h and SUI 4h, then all coins on 1h to 1d (variants 489 to 492),
then the one-wallet test of ema_supertrend_portfolio.py.

Run from the repo root:  venv/bin/python scratch/ema_supertrend_partial.py
"""

import sys

sys.argv = [sys.argv[0], "mine"]
sys.path.insert(0, "scratch")
from concurrent.futures import ProcessPoolExecutor

import numpy as np
import pandas as pd

import ema_supertrend_test as m

base = m.base
LIVE = [("ENAUSD", "2h"), ("SUIUSD", "4h")]


def job(task):
    symbol, value, tfs = task
    d = base.load("delta", symbol, value)
    d.loc[d.low <= 0, "low"] = d[["open", "close"]].min(axis=1)
    out = []
    for tf in tfs:
        c = base.resample(d, base.TFS[tf])
        v = m.signals(c)
        for name, x in (("with", v), ("without", [v[0], v[1], np.full(len(c), np.inf)])):
            trades, line, _ = m.backtest(c, x, curve=True)
            line = np.array(line)
            fall = (np.maximum.accumulate(np.maximum(line, 0)) - line).max()
            t = c.time.to_numpy()
            out += [dict(symbol=symbol, tf=tf, kind=name, time=t[y["entry"]], fall=fall, **{k: y[k] for k in ("side", "net", "gross", "hit", "worst", "closed", "entry", "exit")}) for y in trades]
    return out


def row(g):
    n, when = g.net * 1000, pd.to_datetime(g.time, unit="s")
    late = g.time >= base.SPLIT
    return pd.Series(dict(trades=len(g), hit=g.hit.mean(), won=(n > 0).mean(), avg=n.mean(), net=n.sum(), no_best2=n.sum() - n.nlargest(2).sum(), long=n[g.side > 0].sum(), short=n[g.side < 0].sum(),
        **{str(y): n[when.dt.year == y].sum() for y in (2024, 2025, 2026)}, half1=n[~late].sum(), half2=n[late].sum(), worst=n.min(), best=n.max(), open=n[~g.closed].sum(), t=base.tstat(g.net, when.dt.strftime("%Y-%m"))))  # fmt: skip


def main():
    ref = pd.read_csv(base.OUT / "trades.csv")
    value = m.PRODUCTS.set_index("symbol").contract_value
    tasks = [(s, value[s], [tf for tf in base.TFS if tf in set(g.tf)]) for s, g in ref.groupby("symbol")]
    with ProcessPoolExecutor() as pool:
        a = pd.DataFrame([r for rs in pool.map(job, tasks, chunksize=4) for r in rs])
    keys = ["symbol", "tf"]
    w, o = (a[a.kind == k].reset_index(drop=True) for k in ("with", "without"))
    old, new = ref.groupby(keys).net.sum(), w.groupby(keys).net.sum()
    print("same as the saved results:", len(old) == len(new) and np.allclose(old, new.loc[old.index]))
    assert (w[["symbol", "tf", "entry", "exit", "side"]] == o[["symbol", "tf", "entry", "exit", "side"]]).all().all() and not o.hit.any()
    pd.set_option("display.width", 250)
    for s, tf in LIVE:
        p = [x[(x.symbol == s) & (x.tf == tf)] for x in (w, o)]
        print(f"\n{s} {tf}\n", pd.DataFrame({k: row(x) for k, x in zip(("with", "without"), p)}).round(3).to_string(), "\n fall on the curve $", [round(x.fall.iloc[0] * 1000) for x in p])
        d = (p[1].net.values - p[0].net.values) * 1000
        print("  without minus with, per trade:", np.round(d).astype(int).tolist(), f"better without {(d > 0).sum()}, worse {(d < 0).sum()}, without the best two {np.sort(d)[:-2].sum():+.0f}, t {d.mean() / d.std(ddof=1) * len(d) ** .5:.2f}")
    print("\nALL COINS\n", pd.concat({(tf, k): row(x[x.tf == tf]) for tf in base.TFS for k, x in (("with", w), ("without", o))}, axis=1).T.round(3).to_string())
    diff = w.assign(d=o.net - w.net)
    for tf, g in diff.groupby("tf"):
        c = g.groupby("symbol").d.sum()
        print(f"  {tf}: without better on {(c > 0).sum()} of {(c != 0).sum()} coins, difference ${g.d.sum() * 1000:+,.0f}, without its best two trades ${(g.d.sum() - g.d.nlargest(2).sum()) * 1000:+,.0f}, t {base.tstat(g.d, pd.to_datetime(g.time, unit='s').dt.strftime('%Y-%m')):.2f}")
    k = pd.read_csv(base.OUT / "all_coins.csv")
    k = k[(k.state == "live") & (k.trades >= base.MIN_TRADES) & (k.volume >= base.MIN_VOLUME)]
    both = {n: x.merge(k[keys], on=keys).groupby(keys).apply(row, include_groups=False)[["trades", "won", "avg", "net", "no_best2"]] for n, x in (("with", w), ("without", o))}
    both = both["without"].join(both["with"][["net"]].rename(columns={"net": "net_with"})).sort_values("net", ascending=False).reset_index()
    print("\nTOP 10 WITHOUT, best timeframe of each live coin (hindsight)\n", both.drop_duplicates("symbol").head(10).round(2).to_string(index=False))


def wallet():
    import yaml
    from ema_supertrend_portfolio import END, LIVE as LIVE10, SPLIT, START, batch, cut, mine, simulate, vvv_batch

    coins = yaml.safe_load(open("config/settings.yaml"))["multi_coin"]["ema_supertrend"]["symbols"]
    with ProcessPoolExecutor() as pool:
        live = list(pool.map(batch, LIVE10)) + [vvv_batch()]
    new = [mine(c) for c in coins]
    kinds = {"with": new, "without": [{**b, "raw_trades": [t for t in b["raw_trades"] if t["status"] != "PARTIAL"]} for b in new]}
    print("\nONE $1,000 WALLET")
    for name, a, b in (("12 months", START, END), ("first half", START, SPLIT), ("second half", SPLIT, END)):
        for what, first in (("only ENA and SUI", []), ("all strategies", live)):
            for kind, x in kinds.items():
                r, rows = simulate([cut(y, a, b) for y in first + x])
                own = rows[rows.symbol.isin(["ENAUSD", "SUIUSD"])].groupby("symbol").pnl.sum().round(0).to_dict()
                print(f"  {name:12}{what:18}{kind:8}{r['return_pct']:+7.1f}%  drop {r['max_dd_pct']:4.1f}%  {own}")


if __name__ == "__main__":
    main()
    wallet()
