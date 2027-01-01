#!/usr/bin/env python3
"""Donchian bands: live rules against a mirrored short side and 20/20. Plan fixed 2027-01-01 before any result.

VERSIONS  (candles; each close is compared with the band of the candle before, on Heikin Ashi candles)
                      long entry  long exit  short entry  short exit
          A live      high 20     low 9      low 9        high 20
          B mirror    high 20     low 9      low 20       high 9
          C 20/20     high 20     low 20     low 20       high 20
          Everything else as live: 100 EMA filter, 2 ATR trail, 25% margin stop, half out at 6 ATR, sizing.
DATA      Delta 1h candles and hourly funding, 2h built from 1h, to 25 December 2026. Costs, funding and the
          5% of volume limit as in loss_pause_test.py. Example wallet $1,000.
          LIVE TEN   entries from 25 December 2025. Coins were picked with hindsight, under A's rules: favours A.
          RANDOM     the 100 ten-coin portfolios a year of sip_test.py (2025 and 2026), picked only on volume
                     before the year. The same portfolios for every version. This is the unseen-data test.
          ALL COINS  every coin alone on a $1,000 wallet, entries from 1 January 2025, 1h and 2h.
MARKS     for B and for C, each against A
          1. live ten: higher return, and a worst fall no deeper
          2. live ten: higher return in both halves (split 1 July 2026, each half restarts at $1,000)
          3. random: higher average return in 2025 and in 2026
          4. all coins: average trade above zero after costs, on 1h and on 2h
          5. all coins: t of the monthly difference to A at least 3.8 (about 501 variants tried), on 1h and on 2h
LIMITS    Worst fall is on closed trades. Mostly a falling market, which flatters shorts. ORDERUSD left out (bad price).

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/donchian_bands_test.py
"""

import inspect
import sys
import textwrap
from collections import Counter
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
import donchian_binance_test as base  # sets UTC, no .env
from loss_pause_test import CANDLES, END, LIVE, P, batch, cut, ts
from sip_test import SPLIT, START, WALLET, random_plans, simulate

import numpy as np
import pandas as pd

import strategies.donchian_strategy as ds

VERSIONS = {"A live": (20, 9, 9, 20), "B mirror": (20, 9, 20, 9), "C 20/20": (20, 20, 20, 20)}
Original = ds.DonchianChannelStrategy
FROM = ts("2025-01-01")


def four_band_source():
    """The live backtest loop with separate bands for shorts; only these lines change."""
    src = textwrap.dedent(inspect.getsource(Original.run_backtest))
    swaps = [
        ("upper_channel = df['high'].rolling(window=self.enter_period).max()",
         "upper_channel = df['high'].rolling(window=self.bands[0]).max(); short_exit = df['high'].rolling(window=self.bands[3]).max()"),
        ("lower_channel = df['low'].rolling(window=self.exit_period).min()",
         "lower_channel = df['low'].rolling(window=self.bands[1]).min(); short_entry = df['low'].rolling(window=self.bands[2]).min()"),
        ("self.allow_short and close <= lower_prev and", "self.allow_short and close <= short_entry.iloc[i-1] and"),
        ("if close >= short_exit_channel.iloc[i-1]:", "if close >= short_exit.iloc[i-1]:"),
    ]  # fmt: skip
    for old, new in swaps:
        assert src.count(old) == 1, old
        src = src.replace(old, new)
    return src


def four_band_backtest():
    src = four_band_source()
    scope = dict(vars(ds))
    exec(src, scope)
    return scope["run_backtest"]


class FourBands(Original):
    bands = VERSIONS["A live"]
    run_backtest = four_band_backtest()


def job(task):
    """Runs in a worker, so the version is set here on every call."""
    version, symbol, tf = task
    FourBands.bands = VERSIONS[version]
    base.DonchianChannelStrategy = FourBands
    return batch((symbol, tf))


def original_job(task):
    """The untouched strategy, optionally with another exit_period."""
    symbol, tf, exit_period = task

    class Plain(Original):
        def __init__(self):
            super().__init__()
            self.enter_period, self.exit_period, self.short_exit_period = 20, exit_period, 20

    base.DonchianChannelStrategy = Plain
    return batch((symbol, tf))


def wallet_job(args):
    batches, start, end = args
    r, t = simulate([cut(b, start, end) for b in batches], start, end)
    r.pop("per_coin")
    if len(t):
        t["pct"] = 100 * t.pnl / t.wallet
    return r, t


def usd(x, sign=True):
    n = f"{abs(x):.0f}"
    head, tail = n[:-3], n[-3:]
    while head:
        head, tail = head[:-2], head[-2:] + "," + tail
    return ("-" if x < 0 and n != "0" else "+" if sign else "") + "$" + tail


def tstat(x):
    return x.mean() / x.std() * len(x) ** 0.5


def month_t(t):
    """t of the average trade, trades of one entry month counted as one block."""
    g = t.groupby(t.entry.dt.strftime("%Y-%m")).pct.agg(["sum", "size"])
    mean, n, k = t.pct.mean(), len(t), len(g)
    return mean / (np.sqrt(((g["sum"] - mean * g["size"]) ** 2).sum() * k / (k - 1)) / n)


def sides(t):
    return ", ".join(
        f"{s.lower()}s {len(g)} won {(g.pnl > 0).mean():.0%} avg {g.pct.mean():+.3f}% total {usd(g.pnl.sum())}"
        for s, g in t.groupby("side")
    )


def table(t):
    g = t.groupby(["symbol", "tf"]).pnl
    d = pd.DataFrame(dict(trades=g.size(), won=g.apply(lambda x: f"{(x > 0).mean():.0%}"), avg=g.mean(), profit=g.sum(), without_best_2=g.apply(lambda x: x.sum() - x.nlargest(2).sum())))  # fmt: skip
    return d.sort_values("profit", ascending=False)


SHOW = {k: usd for k in ("avg", "profit", "without_best_2")}


def main():
    assert usd(-1234567) == "-$12,34,567" and usd(999, False) == "$999"
    plans = random_plans()
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    pairs = sorted({(s, tf) for s in coins for tf in ("1h", "2h")} | set(LIVE))
    marks = {v: [] for v in VERSIONS if v != "A live"}
    with ProcessPoolExecutor(10) as pool:
        tasks = [(v, *p) for v in VERSIONS for p in pairs]
        B = dict(zip(tasks, pool.map(job, tasks, chunksize=4)))

        plain = lambda b: [(t["type"], t["entry_time"], t["exit_time"], t["entry_price"], t["exit_price"], t["status"]) for t in b["raw_trades"]]  # fmt: skip
        sample = LIVE + [("BTCUSD", "1h"), ("ETHUSD", "2h"), ("SOLUSD", "1h"), ("DOGEUSD", "2h")]
        for version, period in (("A live", 9), ("C 20/20", 20)):
            for p, o in zip(sample, pool.map(original_job, [(*p, period) for p in sample])):
                assert plain(o) == plain(B[(version, *p)]) and plain(o), (version, p)
        counts = {v: sum(len(B[(v, *p)]["raw_trades"]) for p in pairs) for v in VERSIONS}
        assert len(set(counts.values())) == 3, counts
        print("CHECK four-band loop equals the original strategy for A and C on", len(sample), "coins")

        print("\n===== LIVE TEN =====")
        live = {}
        for name, a, b in (("YEAR", START, END), ("FIRST HALF", START, SPLIT), ("SECOND HALF", SPLIT, END)):
            print(name)
            for v in VERSIONS:
                batches = [B[(v, *p)] for p in LIVE]
                r, t = live[name, v] = wallet_job((batches, a, b))
                print(f"  {v:9} {r['return_pct']:+.0f}% ({usd(r['net_pnl'])}) worst fall {r['max_dd_pct']:.1f}% | {len(t)} trades won {(t.pnl > 0).mean():.1%} avg {usd(t.pnl.mean())} = {t.pct.mean():+.3f}% t {month_t(t):.2f} by month, {tstat(t.pct):.2f} by trade | without best 2 {usd(t.pnl.sum() - t.pnl.nlargest(2).sum())}")  # fmt: skip
                if name == "YEAR":
                    print("            " + sides(t))
                    why = Counter((x["type"].lower(), x["status"]) for q in batches for x in cut(q, a, b)["raw_trades"])
                    print("            exits", dict(sorted(why.items())))
        assert abs(live["YEAR", "A live"][0]["return_pct"] - 496) < 1, "earlier result of the live rules"
        for v in VERSIONS:
            print("\n" + v + "\n" + table(live["YEAR", v][1]).to_string(formatters=SHOW))
        monthly = lambda t: t.groupby(t.entry.dt.strftime("%Y-%m")).pct.sum()
        for v in marks:
            r, a = live["YEAR", v][0], live["YEAR", "A live"][0]
            marks[v].append(r["return_pct"] > a["return_pct"] and r["max_dd_pct"] <= a["max_dd_pct"])
            marks[v].append(all(live[h, v][0]["return_pct"] > live[h, "A live"][0]["return_pct"] for h in ("FIRST HALF", "SECOND HALF")))  # fmt: skip
            d = (monthly(live["YEAR", v][1]) - monthly(live["YEAR", "A live"][1])).fillna(0)
            print(f"{v} - A, % of wallet by entry month: {d.round(1).to_dict()} t {tstat(d):.2f}")

        print("\n===== RANDOM PORTFOLIOS =====")
        jobs = [([B[(v, *c)] for c in cs], a, b) for v in VERSIONS for _, a, b, cs in plans]
        rows = pool.map(wallet_job, jobs, chunksize=5)
        d = pd.DataFrame([dict(version=v, year=y, ret=r["return_pct"], fall=r["max_dd_pct"], trades=len(t), won=100 * (t.pnl > 0).mean(), avg=t.pct.mean(), long=t[t.side == "LONG"].pnl.sum(), short=t[t.side == "SHORT"].pnl.sum(), best2=t.pnl.sum() - t.pnl.nlargest(2).sum()) for (v, (y, *_)), (r, t) in zip([(v, p) for v in VERSIONS for p in plans], rows)])  # fmt: skip
        d["profitable"] = 100.0 * (d.ret > 0)
        m = d.groupby(["year", "version"]).mean()
        print(m.round(3).to_string())
        wide = d.assign(i=d.groupby("version").cumcount()).pivot(index="i", columns="version", values="ret")
        for v in marks:
            marks[v].append(all(m.ret[y, v] > m.ret[y, "A live"] for y in (2025, 2026)))
            print(f"{v} ends higher than A in {[round(100 * (wide[v] > wide['A live'])[a:a + 100].mean()) for a in (0, 100)]}% of portfolios (2025, 2026)")  # fmt: skip

        print("\n===== ALL COINS, each alone =====")
        out = pool.map(wallet_job, [([B[k]], FROM, END) for k in tasks], chunksize=8)
        every = pd.concat([t.assign(version=k[0]) for k, (_, t) in zip(tasks, out) if len(t)])
    ok = {v: [[], []] for v in marks}
    for tf in ("1h", "2h"):
        for v in VERSIONS:
            t = every[(every.version == v) & (every.tf == tf)]
            by = t.groupby("symbol").pnl.sum()
            print(f"{tf} {v:9} {len(t)} trades {len(by)} coins won {(t.pnl > 0).mean():.1%} avg {t.pct.mean():+.4f}% of wallet t {month_t(t):+.2f} | coins in profit {(by > 0).mean():.0%} | {sides(t)} | avg by year {t.groupby(t.entry.dt.year).pct.mean().round(4).to_dict()}")  # fmt: skip
            if v in marks:
                a = every[(every.version == "A live") & (every.tf == tf)]
                diff = monthly(t).sub(monthly(a), fill_value=0)
                print(f"      minus A by month: t {tstat(diff):+.2f}, better in {(diff > 0).sum()} of {len(diff)} months")
                for side in ("LONG", "SHORT"):
                    s = monthly(t[t.side == side]).sub(monthly(a[a.side == side]), fill_value=0)
                    print(f"        {side.lower()}s only: t {tstat(s):+.2f}, better in {(s > 0).sum()} months")
                ok[v][0].append(t.pct.mean() > 0)
                ok[v][1].append(tstat(diff) >= 3.8)
    for v in VERSIONS:
        print(f"\nTOP 10 {v} (hindsight)\n" + table(every[every.version == v]).head(10).to_string(formatters=SHOW))
    for v in marks:
        print("MARKS", v, [bool(x) for x in marks[v] + [all(x) for x in ok[v]]])


if __name__ == "__main__":
    main()
