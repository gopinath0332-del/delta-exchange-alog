#!/usr/bin/env python3
"""Every Delta coin on every timeframe with the live Donchian rules; top 10 to add. Plan fixed 2027-01-02 before any result.

RULES     config/settings.yaml as it is (long 9/9, short 9/20). Costs, funding and volume limit as live backtests.
DATA      Delta 1h candles to 25 December 2026; 2h, 3h, 4h, 6h, 12h and 1d are built from them. 5m and 15m are not
          tested: Delta history for them exists for a few coins only. ORDERUSD left out (bad price).
RANKING   Each coin alone on $1,000, entries from 25 December 2025, by profit after costs. To be listed, a coin must be
          trading now, not be in a live strategy, have at least 30 trades, be in profit in both halves (split 1 July 2026)
          and without its best 2 trades. One row per coin: its best timeframe. Also shown for 1h and 2h only.
CHECK     The same rule, used in the past: rank on the 12 months before 1 July 2025, 1 January 2026 and 1 July 2026
          (halves split in the middle), then hold the 10 picks for the next 6 months as one $1,000 portfolio.
          Coins delisted later stay in. Compared with 200 random tens out of the coin-timeframes with 30 trades.
MARKS     1. the picks make money in all three later periods
          2. they beat at least 95% of the random tens in at least two of three
          3. adding the ten to the live portfolio improves return and worst fall in both halves (hindsight, so necessary only)
LIMITS    One year, mostly falling. About 2,000 coin-timeframes: many look good by luck.

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/donchian_all_coins_test.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
import donchian_binance_test as base  # sets UTC, no .env
import loss_pause_test as lpt
from donchian_bands_test import month_t, tstat, usd
from ema_supertrend_portfolio import mine
from loss_pause_test import CANDLES, END, LIVE, P, RM, cut, settings, ts
from sip_test import SPLIT, START, simulate

import numpy as np
import pandas as pd

HOURS = {"1h": 1, "2h": 2, "3h": 3, "4h": 4, "6h": 6, "12h": 12, "1d": 24}
base.SEC.update({k: v * 3600 for k, v in HOURS.items()})  # same dict in loss_pause_test
read = lpt.load
OTHER = {c["symbol"] for c in settings["multi_coin"]["ema_supertrend"]["symbols"]}
CHECKS = [(ts("2024-07-01"), ts("2025-01-01"), ts("2025-07-01"), ts("2026-01-01")), (ts("2025-01-01"), ts("2025-07-01"), ts("2026-01-01"), ts("2026-07-01")), (ts("2025-07-01"), ts("2026-01-01"), ts("2026-07-01"), END)]  # fmt: skip


def load(symbol, tf):
    raw = read(symbol)
    if tf in ("1h", "2h"):
        return raw  # lpt.batch builds 2h itself
    sec = base.SEC[tf]
    how = dict(time="first", open="first", high="max", low="min", close="last", volume="sum")
    raw = raw.groupby(raw.time // sec).agg(how).reset_index(drop=True)
    raw["time"] = raw.time // sec * sec
    return raw


def stats(batch, a, mid, b):
    """One coin alone on $1,000."""
    r, t = simulate([cut(batch, a, b)], a, b)
    if len(t) < 30:
        return None
    t["pct"] = 100 * t.pnl / t.wallet
    half = [simulate([cut(batch, x, y)], x, y)[0]["return_pct"] for x, y in ((a, mid), (mid, b))]
    return dict(trades=len(t), won=100 * (t.pnl > 0).mean(), avg=t.pnl.mean(), profit=r["net_pnl"], without_best_2=t.pnl.sum() - t.pnl.nlargest(2).sum(), fall=r["max_dd_pct"], h1=half[0], h2=half[1], t=month_t(t), long=t[t.side == "LONG"].pnl.sum(), short=t[t.side == "SHORT"].pnl.sum(), cut_by_volume=100 * r["volume_capped_entries"] / r["total_entries"])  # fmt: skip


def job(task):
    symbol, tf = task
    lpt.load = lambda s: load(s, tf)
    b = lpt.batch((symbol, tf))
    b["raw_trades"] = cut(b, ts("2024-07-01"), END)["raw_trades"]
    raw = read(symbol)
    last = raw[raw.time >= END - 30 * 86400]
    volume = (last.volume * last.close).sum() * lpt.ct.get_contract_value(symbol) / 30
    rows = []
    for k, (a, mid, e) in enumerate([(START, SPLIT, END)] + [c[:3] for c in CHECKS]):
        s = stats(b, a, mid, e) if b["raw_trades"] else None
        if s:
            rows.append(dict(period=k, symbol=symbol, tf=tf, volume=volume, **s))
    return b, rows


def rank(d, n=10):
    d = d[(d.h1 > 0) & (d.h2 > 0) & (d.without_best_2 > 0) & (d.profit > 0)]
    return d.sort_values("profit", ascending=False).drop_duplicates("symbol").head(n)


def hold(args):
    batches, a, b = args
    r = simulate([cut(x, a, b) for x in batches], a, b)[0]
    return r["return_pct"], r["max_dd_pct"]


def show(title, d):
    f = d.copy()
    f["symbol"] = f.symbol.str[:-3]
    for c in ("avg", "profit", "without_best_2", "long", "short"):
        f[c] = f[c].map(usd)
    f["volume"] = f.volume.map(lambda v: usd(v, False))
    print(f"\n{title}\n" + f.drop(columns="period").round(1).to_string(index=False))


def main():
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    tasks = [(s, tf) for tf in HOURS for s in coins]
    trading = set(P[P.state == "live"].symbol)
    with ProcessPoolExecutor(10) as pool:
        out = list(pool.map(job, tasks, chunksize=4))
        B = dict(zip(tasks, (b for b, _ in out)))
        d = pd.DataFrame([r for _, rows in out for r in rows])
        now = d[d.period == 0]
        print("ALL COINS, 12 months, at least 30 trades")
        g = now.groupby("tf")
        print(pd.DataFrame(dict(coins=g.size(), in_profit=g.profit.apply(lambda p: 100 * (p > 0).mean()), passes_filters=g.apply(lambda x: ((x.h1 > 0) & (x.h2 > 0) & (x.without_best_2 > 0)).sum()), median_profit=g.profit.median(), halves_corr=g.apply(lambda x: x.h1.rank().corr(x.h2.rank())))).reindex(list(HOURS)).round(2).to_string())  # fmt: skip
        used = {s for s, _ in LIVE} | OTHER
        free = now[now.symbol.isin(trading - used)]
        top, top12 = rank(free), rank(free[free.tf.isin(["1h", "2h"])])
        show("TOP 10 TO ADD, all timeframes (hindsight)", top)
        show("TOP 10 TO ADD, 1h and 2h only (hindsight)", top12)
        show("TOP 10 with live coins included (hindsight)", rank(now[now.symbol.isin(trading)]))

        print("\nCHECK: the same rule in the past, held for the next 6 months")
        rng, marks = np.random.default_rng(20270102), []
        for name, tfs in (("all timeframes", list(HOURS)), ("1h and 2h", ["1h", "2h"])):
            won, beat = [], []
            for k, (a, mid, b, e) in enumerate(CHECKS, 1):
                x = d[(d.period == k) & d.tf.isin(tfs)]
                alive = [(s, tf) for s, tf in zip(x.symbol, x.tf) if cut(B[s, tf], b, e)["raw_trades"]]
                x = x[[p in set(alive) for p in zip(x.symbol, x.tf)]]
                p = rank(x)
                keys = list(zip(p.symbol, p.tf))
                mine10 = hold(([B[q] for q in keys], b, e))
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
                won.append(mine10[0] > 0)
                beat.append((mine10[0] > r[:, 0]).mean())
                day = pd.Timestamp(b, unit="s").date()
                print(f"{name:15} from {day}: picks {mine10[0]:+.0f}% worst fall {mine10[1]:.0f}%, {sum(v > 0 for v in alone)} of {len(keys)} coins in profit | random tens average {r[:, 0].mean():+.0f}%, fall {r[:, 1].mean():.0f}%, picks beat {100 * beat[-1]:.0f}% | " + " ".join(f"{s[:-3]}/{tf} {v:+.0f}%" for (s, tf), v in zip(keys, alone)))  # fmt: skip
            marks.append([all(won), sum(v >= 0.95 for v in beat) >= 2])

        print("\nADDED TO THE LIVE PORTFOLIO ($1,000, hindsight)")
        live = [B[x] for x in LIVE] + [mine(c) for c in settings["multi_coin"]["ema_supertrend"]["symbols"]]
        size = RM.risk_pct_per_trade, RM.fractional_margin_cap
        for label, extra, scale in (("live 12", None, 1), ("+ 10, same size each", top, 1), ("+ 10, all sizes x 12/22", top, 12 / 22), ("+ 10 of 1h/2h, same size", top12, 1), ("+ 10 of 1h/2h, x 12/22", top12, 12 / 22)):  # fmt: skip
            RM.risk_pct_per_trade, RM.fractional_margin_cap = (v * scale for v in size)
            every = live + ([] if extra is None else [B[q] for q in zip(extra.symbol, extra.tf)])
            line = []
            for a, b in ((START, END), (START, SPLIT), (SPLIT, END)):
                r = simulate([cut(x, a, b) for x in every], a, b)[0]
                line.append(f"{r['return_pct']:+.0f}% fall {r['max_dd_pct']:.1f}% no margin {r['skipped_entries']}")
            print(f"{label:26} year {line[0]} | H1 {line[1]} | H2 {line[2]}")
        RM.risk_pct_per_trade, RM.fractional_margin_cap = size
    print("\nMARKS 1 and 2: all timeframes", marks[0], "| 1h and 2h", marks[1])
    d.to_csv("/tmp/donchian_all_coins.csv" if len(sys.argv) < 2 else sys.argv[1], index=False)


if __name__ == "__main__":
    main()
