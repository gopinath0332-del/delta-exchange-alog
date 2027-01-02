#!/usr/bin/env python3
"""The 12-month top 10 against the live ten, each on one shared $1,000 wallet. Plan fixed 2027-01-02 before any result.

RULES     config/settings.yaml as it is, data and costs as in donchian_top10_test.py. Donchian only, without ENA and SUI.
PERIODS   YEAR 25 December 2025 to 25 December 2026, halves split 1 July 2026, each from $1,000.
          BEFORE 1 July to 25 December 2025: the top 10 was not ranked on it, but only the older coins existed.
STEPS     live ten with only the timeframe changes (EVAA 4h, SKYAI 2h), and with only the coin changes
          (ZEC 2h, AIN 2h, BTW 1h for PI 2h, KITE 2h, SOXLB 1h).
MARKS     top 10 against live: 1. higher return and no deeper worst fall over the year   2. higher return in both halves
          3. higher return in BEFORE   4. t of the monthly difference at least 3.8
LIMITS    The top 10 was ranked on YEAR itself, so marks 1 and 2 favour it. Worst fall is on closed trades.

Run from the repo root (no .env, no network):  venv/bin/python scratch/donchian_top10_portfolio.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
from donchian_top10_test import job
from donchian_bands_test import month_t, sides, tstat, usd
from loss_pause_test import END, cut, ts
from sip_test import SPLIT, START, simulate

import pandas as pd

# the live coins until 2027-01-02, when the top 10 replaced them in settings.yaml
LIVE = [("SKYAIUSD", "1h"), ("RIVERUSD", "1h"), ("BEATUSD", "1h"), ("SOXLBUSD", "1h"), ("HUSD", "2h"), ("EVAAUSD", "2h"), ("PIUSD", "2h"), ("WLDUSD", "2h"), ("KITEUSD", "2h"), ("AIOTUSD", "2h")]  # fmt: skip
TOP = [("RIVERUSD", "1h"), ("ZECUSD", "2h"), ("EVAAUSD", "4h"), ("AINUSD", "2h"), ("BEATUSD", "1h"), ("WLDUSD", "2h"), ("SKYAIUSD", "2h"), ("AIOTUSD", "2h"), ("BTWUSD", "1h"), ("HUSD", "2h")]  # fmt: skip
TF = {("EVAAUSD", "2h"): ("EVAAUSD", "4h"), ("SKYAIUSD", "1h"): ("SKYAIUSD", "2h")}
COIN = {("PIUSD", "2h"): ("ZECUSD", "2h"), ("KITEUSD", "2h"): ("AINUSD", "2h"), ("SOXLBUSD", "1h"): ("BTWUSD", "1h")}
SETS = {"LIVE TEN": LIVE, "TOP 10": TOP, "live, timeframes only": [TF.get(x, x) for x in LIVE], "live, coins only": [COIN.get(x, x) for x in LIVE]}  # fmt: skip
PERIODS = {"YEAR": (START, END), "HALF 1": (START, SPLIT), "HALF 2": (SPLIT, END), "BEFORE": (ts("2025-07-01"), START)}


def main():
    assert {TF.get(x, COIN.get(x, x)) for x in LIVE} == set(TOP)
    tasks = sorted(set(LIVE) | set(TOP))
    with ProcessPoolExecutor(10) as pool:
        B = dict(zip(tasks, (b for b, _ in pool.map(job, tasks))))
    R, T = {}, {}
    for p, (a, b) in PERIODS.items():
        print(f"\n===== {p} =====")
        for name, coins in SETS.items():
            r, t = simulate([cut(B[x], a, b) for x in coins], a, b)
            t["pct"] = 100 * t.pnl / t.wallet
            R[name, p], T[name, p] = r, t
            win, loss = t.pnl[t.pnl > 0].sum(), -t.pnl[t.pnl < 0].sum()
            print(f"{name:22}{usd(r['net_pnl']):>9} ({r['return_pct']:+.0f}%) worst fall {r['max_dd_pct']:.1f}% | {t.symbol.nunique()} coins {len(t)} trades won {(t.pnl > 0).mean():.1%} avg {usd(t.pnl.mean())} = {t.pct.mean():+.3f}% of wallet | profit factor {win / loss:.2f} | t {month_t(t):.2f} | without best 2 {usd(t.pnl.sum() - t.pnl.nlargest(2).sum())} | cut by volume {r['volume_capped_entries']}, no margin {r['skipped_entries']}")  # fmt: skip
    for name in ("LIVE TEN", "TOP 10"):
        t = T[name, "YEAR"]
        print(f"\n{name}, YEAR: {sides(t)}")
        g = t.groupby(["symbol", "tf"]).pnl
        d = pd.DataFrame(dict(trades=g.size(), won=g.apply(lambda x: f"{(x > 0).mean():.0%}"), avg=g.mean(), profit=g.sum(), without_best_2=g.apply(lambda x: x.sum() - x.nlargest(2).sum()))).sort_values("profit", ascending=False)  # fmt: skip
        print(d.to_string(formatters={k: usd for k in ("avg", "profit", "without_best_2")}))
    month = pd.DataFrame({n: T[n, "YEAR"].groupby(T[n, "YEAR"].entry.dt.strftime("%Y-%m")).pct.sum() for n in ("LIVE TEN", "TOP 10")}).fillna(0)  # fmt: skip
    month["difference"] = month["TOP 10"] - month["LIVE TEN"]
    print("\nBY ENTRY MONTH, sum of trade results in % of wallet\n" + month.round(1).to_string())
    beats = {p: R["TOP 10", p]["return_pct"] > R["LIVE TEN", p]["return_pct"] for p in PERIODS}
    t = tstat(month.difference)
    print(f"\nt of the monthly difference {t:.2f}, top 10 better in {(month.difference > 0).sum()} of {len(month)} months")
    print("MARKS", [bool(x) for x in (beats["YEAR"] and R["TOP 10", "YEAR"]["max_dd_pct"] <= R["LIVE TEN", "YEAR"]["max_dd_pct"], beats["HALF 1"] and beats["HALF 2"], beats["BEFORE"], t >= 3.8)])  # fmt: skip


if __name__ == "__main__":
    main()
