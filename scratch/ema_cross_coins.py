#!/usr/bin/env python3
"""Single coins and coin picking for the long-only EMA crosses. Plan fixed 2026-12-26 before any result.

COINS   BTC, ETH, SOL, VVV, BEAT with 10/20, 50/100 and 50/100 above EMA 200, from the trades ema_cross_test.py saved.
        "beats random": share of 1,000 shifted copies of the same signals that made less.
PICKING What the user plans: choose coins from the winners list. At the start of every quarter from October 2024, rank the
        coins by the profit of trades closed so far (at least 5, profit above zero), take the best 5, and trade the entries
        of the next quarter only. No hindsight. Compared with all coins that had 5 closed trades by then.
        Coins delisted later stay in. Daily candles are left out: too few trades.

Run from the repo root, after the three main runs of ema_cross_test.py:  venv/bin/python scratch/ema_cross_coins.py
"""

import numpy as np
import pandas as pd

import ema_cross_test as e

base = e.base
VERSIONS = {"10/20": ("main", 10, 20, False), "50/100": ("50_100_main", 50, 100, False), "50/100 >200": ("50_100_above200_main", 50, 100, True)}
COINS = ["BTCUSD", "ETHUSD", "SOLUSD", "VVVUSD", "BEATUSD"]
QUARTERS = [int(t.timestamp()) for t in pd.date_range("2024-10-01", "2027-01-01", freq="QS")]


def pick(a, count=5):
    """Profit per trade of the picked coins and of all eligible ones, entries of the next quarter only."""
    rows = []
    for start, end in zip(QUARTERS, QUARTERS[1:]):
        past = a[(a.exit_time < start) & a.closed].groupby("symbol").net.agg(["size", "sum"])
        past = past[past["size"] >= 5]
        best = past[past["sum"] > 0].nlargest(count, "sum").index
        now = a[(a.entry_time >= start) & (a.entry_time < end)]
        p, everyone = now[now.symbol.isin(best)], now[now.symbol.isin(past.index)]
        rows.append(dict(quarter=pd.Timestamp(start, unit="s").to_period("Q"), picks=" ".join(s[:-3] for s in best), trades=len(p),
                         net=p.net.sum() * 1000, avg=p.net.mean(), all_avg=everyone.net.mean(), all_sum=everyone.net.sum() * 1000, all_n=len(everyone)))  # fmt: skip
    return pd.DataFrame(rows)


def main():
    products = pd.read_csv(base.DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
    data = {s: base.load("delta", s, products.contract_value[s]) for s in COINS}
    rows, totals = [], []
    for name, (folder, e.FAST, e.SLOW, e.TREND) in VERSIONS.items():
        a = pd.read_csv(f"reports/ema_cross/{folder}/trades.csv")
        warm = max(100, 2 * e.SLOW)
        for s in COINS:
            for tf, hours in base.TFS.items():
                x = a[(a.symbol == s) & (a.tf == tf)]
                if len(x) < 5:
                    continue
                c = base.resample(data[s], hours)
                used, rng = e.signals(c)[0][warm:], np.random.default_rng(7)
                run = lambda v: sum(y["net"] for y in base.backtest(c, [np.r_[np.zeros(warm, int), v]], start=warm)[0])
                assert np.isclose(run(used), x.net.sum())
                luck = np.mean([run(np.roll(used, k)) < x.net.sum() for k in rng.integers(20, len(used) - 19, 1000)])
                first, best = x.net[x.entry_time < base.SPLIT].sum(), x.net.nlargest(3).cumsum().to_numpy()
                rows.append(dict(coin=s[:-3], version=name, tf=tf, trades=len(x), win=f"{(x.net > 0).mean():.0%}", avg=f"{x.net.mean():+.2%}",
                                 net=round(1000 * x.net.sum()), no_best1=round(1000 * (x.net.sum() - best[0])), no_best2=round(1000 * (x.net.sum() - best[1])),
                                 before=round(1000 * first), after=round(1000 * (x.net.sum() - first)), beats_random=f"{luck:.1%}",
                                 t=round(base.tstat(x.net, pd.to_datetime(x.entry_time, unit="s").dt.strftime("%Y-%m")), 2),
                                 open=round(1000 * x.net[~x.closed].sum()), first_trade=pd.Timestamp(x.entry_time.min(), unit="s").date()))  # fmt: skip
        for tf in ("1h", "2h", "4h"):
            q = pick(a[a.tf == tf])
            totals.append(dict(version=name, tf=tf, trades=q.trades.sum(), net=round(q.net.sum()), avg=f"{q.net.sum() / q.trades.sum() / 1000:+.2%}",
                               all_avg=f"{q.all_sum.sum() / q.all_n.sum() / 1000:+.2%}", quarters_up=f"{(q.net > 0).sum()} of {len(q)}",
                               no_best_quarter=round(q.net.sum() - q.net.max())))  # fmt: skip
            if tf == "2h" or name == "10/20":
                print(f"\n{name} {tf}\n", q.assign(net=q.net.round(), avg=(q.avg * 100).round(2), all_avg=(q.all_avg * 100).round(2)).drop(columns=["all_sum", "all_n"]).to_string(index=False))
    print("\nCOINS\n", pd.DataFrame(rows).sort_values(["coin", "version"], kind="stable").to_string(index=False))
    print("\nPICKING THE BEST 5 EVERY QUARTER\n", pd.DataFrame(totals).to_string(index=False))


if __name__ == "__main__":
    toy = pd.DataFrame(dict(symbol=["AUSD"] * 6 + ["BUSD"] * 6, net=[0.1] * 5 + [-0.2] + [-0.1] * 5 + [0.5], closed=True,
                            entry_time=([QUARTERS[0] - 99] * 5 + [QUARTERS[0] + 1]) * 2, exit_time=([QUARTERS[0] - 1] * 5 + [QUARTERS[0] + 9]) * 2))  # fmt: skip
    first = pick(toy).iloc[0]
    assert first.picks == "A" and first.trades == 1 and np.isclose(first.net, -200) and np.isclose(first.all_avg, 0.15)
    main()
