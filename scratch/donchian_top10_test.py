#!/usr/bin/env python3
"""Top 10 Delta coins on 1h, 2h and 4h with the live Donchian settings. Plan fixed 2027-01-01 before any result.

RULES     config/settings.yaml as it is (long 9/9, short 9/20). Fees, slippage, funding and the volume limit included.
DATA      delta_crypto_data_1H_from_2024 to 25 December 2026; 2h and 4h are built from it. ORDERUSD left out (bad price).
RANKING   Each coin alone on $1,000, by profit after costs. At least 30 trades, trading now, live coins included,
          one row per coin (its best timeframe), no other filter. Headline: entries from 25 December 2025, the same
          12 months for all. Second table: from 1 July 2024, the whole usable history.
CHECK     The same ranking on the 12 months before 1 July 2025, 1 January 2026 and 1 July 2026 (coins delisted later
          stay in), the ten picks then held 6 months as one $1,000 portfolio, against 200 random tens.
MARKS     1. at least one coin of the headline ten reaches t 3.8   2. past picks made money in all three periods
          3. past picks beat 95% of the random tens in at least two of three
LIMITS    Picked after the test, so hindsight. Worst fall is on closed trades.

Run from the repo root (no .env, no network):  venv/bin/python scratch/donchian_top10_test.py OUT.csv
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
from donchian_all_coins_test import CHECKS, OTHER, load, read, stats
import loss_pause_test as lpt
from donchian_bands_test import usd
from loss_pause_test import CANDLES, END, LIVE, P, cut, settings, ts
from sip_test import SPLIT, START, simulate

import numpy as np
import pandas as pd

TFS = ["1h", "2h", "4h"]
FULL = ts("2024-07-01")
PERIODS = [(START, SPLIT, END), (FULL, ts("2025-10-01"), END)] + [c[:3] for c in CHECKS]


def job(task):
    symbol, tf = task
    lpt.load = lambda s: load(s, tf)
    b = cut(lpt.batch(task), FULL, END)
    raw = read(symbol)
    last = raw[raw.time >= END - 30 * 86400]
    volume = (last.volume * last.close).sum() * lpt.ct.get_contract_value(symbol) / 30
    rows = []
    for k, p in enumerate(PERIODS):
        s = stats(b, *p) if b["raw_trades"] else None
        if s:
            if k == 1:
                t = simulate([b], FULL, END)[1]
                s |= {f"y{y}": t[t.entry.dt.year == y].pnl.sum() for y in (2024, 2025, 2026)}
            rows.append(dict(period=k, symbol=symbol, tf=tf, volume=volume, **s))
    return b, rows


def rank(d, n=10):
    return d.sort_values("profit", ascending=False).drop_duplicates("symbol").head(n)


def hold(args):
    batches, a, b = args
    r = simulate([cut(x, a, b) for x in batches], a, b)[0]
    return r["return_pct"], r["max_dd_pct"]


def show(title, d):
    f = d.drop(columns="period").dropna(axis=1).copy()
    f.insert(2, "live", ["same" if (s, tf) in LIVE else "other tf" if s in dict(LIVE) else "EMA+ST" if s in OTHER else "-" for s, tf in zip(f.symbol, f.tf)])
    f["symbol"] = f.symbol.str[:-3]
    for c in f.columns.intersection(["avg", "profit", "without_best_2", "long", "short", "y2024", "y2025", "y2026"]):
        f[c] = f[c].map(usd)
    f["volume"] = f.volume.map(lambda v: usd(v, False))
    print(f"\n{title}\n" + f.round(1).to_string(index=False))


def main():
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    tasks = [(s, tf) for tf in TFS for s in coins]
    trading = set(P[P.state == "live"].symbol)
    print("RULES", settings["strategies"]["donchian_channel"])
    print(f"{len(coins)} coins, {len(trading & set(coins))} trading now")
    with ProcessPoolExecutor(10) as pool:
        out = list(pool.map(job, tasks, chunksize=4))
        B = dict(zip(tasks, (b for b, _ in out)))
        d = pd.DataFrame([r for _, rows in out for r in rows])
        d.to_csv(sys.argv[1], index=False)
        for k, name in enumerate(("12 MONTHS from 25 December 2025", "WHOLE HISTORY from 1 July 2024")):
            x = d[(d.period == k) & d.symbol.isin(trading)]
            g = x.groupby("tf")
            print(f"\n===== {name} =====")
            print(pd.DataFrame(dict(tested=g.size(), under_30_trades=len(trading & set(coins)) - g.size(), in_profit_pct=g.profit.apply(lambda p: 100 * (p > 0).mean()), median=g.profit.median().map(usd), average=g.profit.mean().map(usd), best_t=g.t.max())).round(1).to_string())
            show("TOP 10, all three timeframes", rank(x))
            for tf in TFS:
                show(f"TOP 10 on {tf}", rank(x[x.tf == tf]))

        z = d[(d.period == 0) & (d.symbol == "ZECUSD") & (d.tf == "2h")].iloc[0]
        print(f"\nHARNESS ZEC 2h {z.trades:.0f} trades {usd(z.profit)} (earlier script: 105, +$440)")
        r, t = simulate([cut(B[x], START, END) for x in LIVE], START, END)
        print(f"LIVE TEN as one $1,000 wallet, 12 months: {usd(r['net_pnl'])}, worst fall {r['max_dd_pct']:.1f}%, {len(t)} trades, won {(t.pnl > 0).mean():.1%}")

        print("\nCHECK: the same ranking in the past, held for the next 6 months")
        rng, won, beat = np.random.default_rng(20270101), [], []
        for k, (a, mid, b, e) in enumerate(CHECKS, 2):
            x = d[d.period == k]
            alive = [q for q in zip(x.symbol, x.tf) if cut(B[q], b, e)["raw_trades"]]
            x = x[[q in set(alive) for q in zip(x.symbol, x.tf)]]
            p = rank(x)
            keys = list(zip(p.symbol, p.tf))
            mine = hold(([B[q] for q in keys], b, e))
            jobs = []
            for _ in range(200):
                seen = {}
                for i in rng.permutation(len(alive)):
                    seen.setdefault(alive[i][0], alive[i])
                    if len(seen) == 10:
                        break
                jobs.append(([cut(B[q], b, e) for q in seen.values()], b, e))
            r = np.array(list(pool.map(hold, jobs, chunksize=10)))
            alone = [hold(([B[q]], b, e))[0] for q in keys]
            won.append(mine[0] > 0)
            beat.append((mine[0] > r[:, 0]).mean())
            print(f"from {pd.Timestamp(b, unit='s').date()}: picks {mine[0]:+.0f}% worst fall {mine[1]:.0f}%, {sum(v > 0 for v in alone)} of 10 in profit | random tens {r[:, 0].mean():+.0f}%, picks beat {100 * beat[-1]:.0f}% | " + " ".join(f"{s[:-3]}/{tf} {v:+.0f}%" for (s, tf), v in zip(keys, alone)))
    top = rank(d[(d.period == 0) & d.symbol.isin(trading)])
    print("\nMARKS", [bool(top.t.max() >= 3.8), all(won), sum(v >= 0.95 for v in beat) >= 2])


if __name__ == "__main__":
    main()
