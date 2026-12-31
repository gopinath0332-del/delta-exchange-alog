#!/usr/bin/env python3
"""A monthly deposit (SIP) of Rs 5,000 into the trading account, against no deposit. Plan fixed 2026-12-31 before any result.

RULES     The live strategies as in config/settings.yaml, unchanged: Donchian on ten coins, EMA + Supertrend on ENA and SUI.
          Rs 5,000 is added at 00:00 UTC on the 1st of each month and stays in. Later trades are sized on the bigger wallet.
MONEY     Start $1,000 = Rs 85,000 (example). Rs 85 = $1, Delta India's fixed rate as I know it, not confirmed by a source.
DATA      Entries from 25 December 2025 to 25 December 2026 (12 deposits). Costs, funding and the 5% of volume limit as in
          loss_pause_test.py. RANDOM: the same 100 ten-coin portfolios a year as there (11 deposits), chosen only on volume
          before each year, so without hindsight. Donchian only.
MEASURE   extra profit = profit with SIP - profit without. The deposits themselves are never profit.
          Worst fall in % ignores deposits (unit value); in rupees it is the fall of the running profit.
LIMITS    The live coins were picked with hindsight. Falls are on closed trades. No tax, no deposit cost.

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/sip_test.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

sys.path.insert(0, "scratch")
from ema_supertrend_portfolio import mine  # sets UTC, no .env
from loss_pause_test import CANDLES, DAY, END, LIVE, P, batch, ct, cut, load, settings, ts

import numpy as np
import pandas as pd

from backtest.portfolio_engine import SharedWalletPortfolioEngine

RATE, SIP, WALLET, START, SPLIT = 85.0, 5000.0, 1000.0, ts("2025-12-25"), ts("2026-07-01")


def rs(usd, sign=False):
    n = f"{abs(usd * RATE):.0f}"
    head, tail = n[:-3], n[-3:]
    while head:
        head, tail = head[:-2], head[-2:] + "," + tail
    return ("-" if usd < 0 and n != "0" else "+" if sign else "") + "₹" + tail


def firsts(start, end):
    days = pd.date_range(pd.Timestamp(start, unit="s"), pd.Timestamp(end, unit="s"), freq="MS")
    return [d.to_pydatetime() for d in days if start < d.timestamp() < end]


class Log:
    """Notes each trade (partial exits joined) and the running profit; blocks nothing."""

    def __init__(self):
        self.trades, self.profit = {}, [0.0]

    def allows(self, seg, wallet):
        self.trades[seg["trade_key"]] = dict(symbol=seg["symbol"], tf=seg["timeframe"], side=seg["type"], entry=seg["dt_entry"], wallet=wallet, pnl=None)
        return True

    def on_close(self, seg, pnl, wallet):
        t = self.trades[seg["trade_key"]]
        t["pnl"] = (t["pnl"] or 0.0) + pnl
        self.profit.append(self.profit[-1] + pnl)


def simulate(batches, start, end, sip=0.0, wallet=WALLET):
    log = Log()
    paid = [(d, sip / RATE) for d in firsts(start, end)] if sip else []
    r = SharedWalletPortfolioEngine(wallet, entry_gate=log, deposits=paid).run(batches)
    t = pd.DataFrame([x for x in log.trades.values() if x["pnl"] is not None])
    p = np.array(log.profit)
    r["fall_usd"] = (np.maximum.accumulate(p) - p).max()
    r["xirr"] = xirr([(start, wallet)] + [(d.timestamp(), a) for d, a in paid], r["final_wallet"], end)
    return r, t


def xirr(flows, final, end):
    """Yearly growth rate at which the payments reach ``final``."""
    lo, hi = -0.9999, 1000.0
    for _ in range(200):
        mid = (lo + hi) / 2
        value = sum(a * (1 + mid) ** ((end - t) / (365 * DAY)) for t, a in flows)
        lo, hi = (mid, hi) if value < final else (lo, mid)
    return 100 * lo


def show(name, r, t):
    print(f"{name:16} put in {rs(r['total_invested'])}  final {rs(r['final_wallet'])}  profit {rs(r['net_pnl'], True)} ({r['return_pct']:+.0f}% of money put in)  xirr {r['xirr']:+.0f}%"
          f"  worst fall {r['max_dd_pct']:.1f}% / {rs(r['fall_usd'])}  trades {len(t)}, won {(t.pnl > 0).mean():.1%}, avg {rs(t.pnl.mean(), True)}"
          f"  cut for volume {r['volume_capped_entries']}, too thin {r['volume_skipped_entries']}, no margin {r['skipped_entries']}")  # fmt: skip


def random_plans():
    """The portfolios of loss_pause_test.main(): same code, same seed."""
    rng = np.random.default_rng(20261226)
    volume = {}
    for s in [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]:
        raw = load(s)
        volume[s] = (raw.volume * raw.close * ct.get_contract_value(s)).groupby(raw.time // DAY).sum()
    volume, plans = pd.DataFrame(volume), []
    for year in (2025, 2026):
        start, end = ts(f"{year}-01-01"), min(ts(f"{year + 1}-01-01"), END)
        before = volume.loc[start // DAY - 90 : start // DAY - 1]
        pool60 = before.sum()[before.iloc[:7].notna().any()].nlargest(60).index
        for _ in range(100):
            pick = rng.choice(pool60, 10, replace=False)
            plans.append((year, start, end, [(s, "1h" if i < 4 else "2h") for i, s in enumerate(pick)]))
    return plans


def random_job(args):
    batches, start, end = args
    a, b = (simulate(batches, start, end, s)[0] for s in (0.0, SIP))
    return dict(plain=a["net_pnl"], sip=b["net_pnl"], plain_pct=a["return_pct"], sip_pct=b["return_pct"], fall=a["max_dd_pct"], sip_fall=b["max_dd_pct"], paid=b["total_invested"] - WALLET, trades=a["total_entries"])


def self_check():
    assert rs(1234567 / RATE) == "₹12,34,567" and rs(-52302 / RATE) == "-₹52,302" and rs(999 / RATE, True) == "+₹999"
    assert len(firsts(START, END)) == 12 and len(firsts(ts("2025-01-01"), ts("2026-01-01"))) == 11
    assert abs(xirr([(0, 100.0)], 150.0, 365 * DAY) - 50) < 1e-6


def main():
    self_check()
    plans = random_plans()
    tasks = sorted({t for p in plans for t in p[3]} | set(LIVE))
    with ProcessPoolExecutor(10) as pool:
        B = dict(zip(tasks, pool.map(batch, tasks, chunksize=4)))
        ten = [B[t] for t in LIVE]
        r, _ = simulate([cut(b, START, END) for b in ten], START, END)
        print(f"CHECK Donchian ten alone {r['return_pct']:+.0f}%, worst fall {r['max_dd_pct']:.1f}% (loss_pause_results.md: +496%, 20.1%)")
        every = ten + [mine(c) for c in settings["multi_coin"]["ema_supertrend"]["symbols"]]
        for name, a, b in (("12 MONTHS", START, END), ("FIRST HALF", START, SPLIT), ("SECOND HALF", SPLIT, END)):
            live = [cut(x, a, b) for x in every]
            (r0, t0), (r1, t1) = simulate(live, a, b), simulate(live, a, b, SIP)
            print(f"\n{name}")
            show("without SIP", r0, t0)
            show("with SIP", r1, t1)
            print(f"  extra profit {rs(r1['net_pnl'] - r0['net_pnl'], True)} on {rs(r1['total_invested'] - WALLET)} of deposits")
            if name != "12 MONTHS":
                continue
            for what, t in (("without", t0), ("with", t1)):
                print(f"  {what}: " + ", ".join(f"{s} {len(g)} trades {rs(g.pnl.sum(), True)}" for s, g in t.groupby("side"))
                      + f", best 2 trades {rs(t.pnl.nlargest(2).sum(), True)}, by entry year " + str({y: rs(g.pnl.sum(), True) for y, g in t.groupby(t.entry.dt.year)}))
            pct = 100 * t0.pnl / t0.wallet
            print(f"  t of average trade (% of wallet, no SIP) {pct.mean() / pct.std() * len(pct) ** 0.5:.2f}, bar about 3.8")
            g = t1.groupby(["symbol", "tf"]).pnl
            top = pd.DataFrame(dict(trades=g.size(), won=g.apply(lambda x: f"{(x > 0).mean():.0%}"), avg=g.mean(), profit=g.sum(), without_best_2=g.apply(lambda x: x.sum() - x.nlargest(2).sum()), no_sip=t0.groupby(["symbol", "tf"]).pnl.sum())).sort_values("profit", ascending=False)
            print(top.to_string(formatters={k: lambda x: rs(x, True) for k in ("avg", "profit", "without_best_2", "no_sip")}))
        print("\nSTART WALLET (information)")
        live = [cut(x, START, END) for x in every]
        for w in (500.0, 1000.0, 2500.0, 5000.0):
            r0, r1 = simulate(live, START, END, wallet=w)[0], simulate(live, START, END, SIP, w)[0]
            print(f"  {rs(w)}: profit {rs(r0['net_pnl'], True)} -> {rs(r1['net_pnl'], True)}, extra {rs(r1['net_pnl'] - r0['net_pnl'], True)}")
        jobs = [([cut(B[t], a, b) for t in coins], a, b) for _, a, b, coins in plans]
        d = pd.DataFrame(pool.map(random_job, jobs, chunksize=5))
    d["year"] = [p[0] for p in plans]
    print("\nRANDOM PORTFOLIOS (100 a year, coins not picked with hindsight)")
    for year, g in d.groupby("year"):
        extra = g.sip - g.plain
        print(f"  {year}: average profit {rs(g.plain.mean(), True)} ({g.plain_pct.mean():+.0f}%) -> {rs(g.sip.mean(), True)} ({g.sip_pct.mean():+.0f}%), deposits {rs(g.paid.mean())},"
              f" extra mean {rs(extra.mean(), True)} median {rs(extra.median(), True)}, SIP money gained in {(extra > 0).mean():.0%}, in profit {(g.plain > 0).mean():.0%} -> {(g.sip > 0).mean():.0%}, worst fall {g.fall.mean():.0f}% -> {g.sip_fall.mean():.0f}%, entries {g.trades.mean():.0f}")  # fmt: skip


if __name__ == "__main__":
    main()
