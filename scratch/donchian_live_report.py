#!/usr/bin/env python3
"""Detailed backtest of the Donchian rules exactly as they are in config/settings.yaml and the live strategy class.

DATA      Delta 1h candles and hourly funding, 2h built from 1h, to 25 December 2026. Example wallet $1,000.
          LIVE TEN   entries from 25 December 2025 (coins picked with hindsight)
          RANDOM     100 ten-coin portfolios a year, 2025 and 2026, picked only on volume before the year (unseen data)
          ALL COINS  every coin alone on $1,000, entries from 1 January 2025, 1h and 2h
MARKS     average trade above zero and t (by entry month) at least 3.8 on the live ten; profit in both halves;
          profit without the best 2 trades; random portfolios make money on average in 2025 and in 2026.

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/donchian_live_report.py
"""

import json
import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
import donchian_live_html
from donchian_bands_test import FROM, SHOW, month_t, sides, table, tstat, usd, wallet_job
from ema_supertrend_portfolio import mine
from loss_pause_test import CANDLES, END, LIVE, P, batch, ct, cut, settings
from sip_test import SPLIT, START, WALLET, Log, random_plans, simulate

import numpy as np
import pandas as pd

import core.config as cc
from backtest.portfolio_engine import SharedWalletPortfolioEngine


class Detail(Log):
    """Also keeps every exit: when, why and how much."""

    def __init__(self):
        super().__init__()
        self.exits = []

    def on_close(self, seg, pnl, wallet):
        super().on_close(seg, pnl, wallet)
        self.trades[seg["trade_key"]]["exit"] = seg["dt_exit"]
        self.exits.append(dict(side=seg["type"], why=seg["status"], pnl=pnl, when=seg["dt_exit"], wallet=wallet))


def longest_loss_run(won):
    best = run = 0
    for w in won:
        run = 0 if w else run + 1
        best = max(best, run)
    return best


def line(name, r, t):
    print(f"{name:12} {r['return_pct']:+.1f}% ({usd(r['net_pnl'])}) worst fall {r['max_dd_pct']:.1f}% | {len(t)} trades won {(t.pnl > 0).mean():.1%} avg {usd(t.pnl.mean())} = {t.pct.mean():+.3f}% of wallet | t {month_t(t):.2f} by month {tstat(t.pct):.2f} by trade | profit factor {t.pnl[t.pnl > 0].sum() / -t.pnl[t.pnl < 0].sum():.2f} | without best 2 {usd(t.pnl.sum() - t.pnl.nlargest(2).sum())}")  # fmt: skip


def facts(r, t):
    """The numbers of one run for the HTML file."""
    return dict(ret=r["return_pct"], profit=r["net_pnl"], fall=r["max_dd_pct"], trades=len(t), won=100 * (t.pnl > 0).mean(), avg=t.pct.mean(), pf=t.pnl[t.pnl > 0].sum() / -t.pnl[t.pnl < 0].sum(), best2=t.pnl.sum() - t.pnl.nlargest(2).sum(), t=month_t(t), t_trade=tstat(t.pct))  # fmt: skip


def rows(d):
    return json.loads(d.reset_index().to_json(orient="records"))


def main():
    out = dict(runs={}, sens=[])
    print("RULES", {k: v for k, v in settings["strategies"]["donchian_channel"].items()})
    plans = random_plans()
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    pairs = sorted({(s, tf) for s in coins for tf in ("1h", "2h")} | set(LIVE))
    with ProcessPoolExecutor(10) as pool:
        B = dict(zip(pairs, pool.map(batch, pairs, chunksize=4)))
        rand = list(pool.map(wallet_job, [([B[c] for c in cs], a, b) for _, a, b, cs in plans], chunksize=5))
        alone = list(pool.map(wallet_job, [([B[p]], FROM, END) for p in pairs], chunksize=8))

    print("\n===== LIVE TEN =====")
    for name, a, b in (("FIRST HALF", START, SPLIT), ("SECOND HALF", SPLIT, END)):
        q = wallet_job(([B[p] for p in LIVE], a, b))
        line(name, *q)
        out["runs"][name] = facts(*q)
    live, log = [cut(B[p], START, END) for p in LIVE], Detail()
    r = SharedWalletPortfolioEngine(WALLET, entry_gate=log).run(live)
    t = pd.DataFrame([x for x in log.trades.values() if x["pnl"] is not None])
    t["pct"] = 100 * t.pnl / t.wallet
    line("YEAR", r, t)
    out["runs"]["YEAR"] = facts(r, t)
    out["sides"] = [dict(side=s, trades=len(g), won=100 * (g.pnl > 0).mean(), avg=g.pct.mean(), profit=g.pnl.sum()) for s, g in t.groupby("side")]
    print("sides:", sides(t))
    x = pd.DataFrame(log.exits)
    out["wallet"] = [[int(a.timestamp()), round(b, 2)] for a, b in zip(x.when, x.wallet)]
    w = np.maximum.accumulate(np.r_[WALLET, x.wallet])[1:]
    low = (w - x.wallet).div(w).idxmax()
    top = x.wallet[:low].idxmax()
    later = x[low:][x.wallet[low:] >= w[low]]
    print(f"deepest fall {x.when[top]} to {x.when[low]}, back at {later.when.iloc[0] if len(later) else 'not yet'}")
    out["fall"] = [str(x.when[top]), str(x.when[low]), str(later.when.iloc[0]) if len(later) else None]
    hours = (t.exit - t.entry).dt.total_seconds() / 3600
    wins, losses = t[t.pnl > 0], t[t.pnl < 0]
    print(f"avg win {usd(wins.pnl.mean())} ({wins.pct.mean():+.2f}%) avg loss {usd(losses.pnl.mean())} ({losses.pct.mean():+.2f}%) best {t.pct.max():+.2f}% worst {t.pct.min():+.2f}% | hours held: median {hours.median():.0f}, wins {hours[t.pnl > 0].median():.0f}, losses {hours[t.pnl < 0].median():.0f} | longest losing run {longest_loss_run(t.sort_values('exit').pnl > 0)}")  # fmt: skip
    out["shape"] = dict(win=wins.pnl.mean(), win_pct=wins.pct.mean(), loss=losses.pnl.mean(), loss_pct=losses.pct.mean(), best=t.pct.max(), worst=t.pct.min(), win_h=hours[t.pnl > 0].median(), loss_h=hours[t.pnl < 0].median(), run=longest_loss_run(t.sort_values("exit").pnl > 0), cut=r["volume_capped_entries"])  # fmt: skip
    print(f"funding paid {usd(r['total_funding'])}, entries {r['total_entries']}, cut by volume {r['volume_capped_entries']}, too thin {r['volume_skipped_entries']}, no margin {r['skipped_entries']}, biggest margin in use {usd(r['max_locked_margin'], False)}")  # fmt: skip
    print("\nEXITS\n" + x.groupby(["side", "why"]).pnl.agg(exits="size", won=lambda p: f"{(p > 0).mean():.0%}", avg="mean", total="sum").to_string(formatters=dict(avg=usd, total=usd)))  # fmt: skip
    out["exits"] = rows(x.groupby(["side", "why"]).pnl.agg(exits="size", total="sum"))
    m = t.groupby(t.entry.dt.strftime("%Y-%m")).agg(trades=("pnl", "size"), won=("pnl", lambda p: f"{(p > 0).mean():.0%}"), pct=("pct", "sum"), profit=("pnl", "sum"))  # fmt: skip
    print("\nBY ENTRY MONTH\n" + m.round(1).to_string(formatters=dict(profit=usd)))
    print("\n" + table(t).to_string(formatters=SHOW))
    out["months"], out["coins"] = rows(m.rename_axis("month")), rows(table(t))
    for n in (1, 2, 3):
        keep = table(t).index[n:].get_level_values(0)
        q = simulate([b for b in live if b["symbol"] in set(keep)], START, END)[0]
        out["sens"].append([f"Without the best {n} coins" if n > 1 else "Without the best coin", q["return_pct"], q["max_dd_pct"]])
        print(f"without the best {n} coins: {q['return_pct']:+.0f}%, worst fall {q['max_dd_pct']:.1f}%")
    both, _ = simulate(live + [cut(mine(c), START, END) for c in settings["multi_coin"]["ema_supertrend"]["symbols"]], START, END)  # fmt: skip
    print(f"together with EMA + Supertrend (ENA, SUI): {both['return_pct']:+.0f}%, worst fall {both['max_dd_pct']:.1f}%")

    out["sens"].append(["Together with EMA + Supertrend (ENA, SUI)", both["return_pct"], both["max_dd_pct"]])

    bt, saved = cc._config.backtesting, {}
    for k, v in dict(slippage_base=0.0, slippage_impact_rate=0.0, funding_enabled=False).items():
        saved[k] = getattr(bt, k)
        setattr(bt, k, v)
    meta = ct._METADATA_CACHE
    ct._METADATA_CACHE = {s: {**v, "taker_commission_rate": 0.0} for s, v in meta.items()}
    free, f = simulate(live, START, END)
    out["sens"].append(["Before all costs", free["return_pct"], free["max_dd_pct"]])
    print(f"before all costs: {free['return_pct']:+.0f}%, average trade {(100 * f.pnl / f.wallet).mean():+.3f}% of wallet")
    ct._METADATA_CACHE = meta
    for k, v in saved.items():
        setattr(bt, k, v)
    for factor in (1.5, 2.0):
        bt.slippage_base = saved["slippage_base"] * factor
        q = simulate(live, START, END)[0]
        out["sens"].append([f"Slippage {factor:g} times higher", q["return_pct"], q["max_dd_pct"]])
        print(f"slippage x{factor}: {q['return_pct']:+.0f}%, worst fall {q['max_dd_pct']:.1f}%")
    bt.slippage_base = saved["slippage_base"]

    print("\n===== RANDOM PORTFOLIOS =====")
    d = pd.DataFrame([dict(year=p[0], ret=q["return_pct"], fall=q["max_dd_pct"], trades=len(u), won=100 * (u.pnl > 0).mean(), avg=u.pct.mean(), long=u[u.side == "LONG"].pnl.sum(), short=u[u.side == "SHORT"].pnl.sum()) for p, (q, u) in zip(plans, rand)])  # fmt: skip
    print(d.groupby("year").agg(["mean"]).round(3).to_string())
    print(d.groupby("year").ret.describe().round(1).to_string(), "\nin profit", (d.ret > 0).groupby(d.year).mean().to_dict())

    out["random"] = d.to_dict("records")
    print("\n===== ALL COINS, each alone =====")
    every = pd.concat([u for _, u in alone if len(u)], ignore_index=True)
    out["all"] = []
    for tf, u in every.groupby("tf"):
        by = u.groupby("symbol").pnl.sum()
        out["all"].append(dict(tf=tf, trades=len(u), won=100 * (u.pnl > 0).mean(), avg=u.pct.mean(), t=month_t(u), profitable=100 * (by > 0).mean()))
        print(f"{tf}: {len(u)} trades {len(by)} coins won {(u.pnl > 0).mean():.1%} avg {u.pct.mean():+.4f}% t {month_t(u):+.2f} coins in profit {(by > 0).mean():.0%} | {sides(u)} | by year {u[u.entry >= '2025'].groupby(u.entry.dt.year[u.entry >= '2025']).pct.mean().round(4).to_dict()}")  # fmt: skip
    out["top"] = rows(table(every).head(10))
    donchian_live_html.write(out)
    print("\nTOP 10 (hindsight)\n" + table(every).head(10).to_string(formatters=SHOW))


if __name__ == "__main__":
    main()
