#!/usr/bin/env python3
"""Which Donchian band combination made the most, and does the choice hold up? Plan fixed 2027-01-01 before any result.

GRID      long entry high 9, 20, 30, 55 x long exit low 5, 9, 20 x short entry low 9, 20, 30, 55 x short exit
          high 5, 9, 20 = 144 combinations, written long entry/exit | short entry/exit. Live is 20/9 | 9/20.
          Everything else is live, as in donchian_bands_test.py (same data, costs, wallet, periods).
DATA      LIVE TEN and the 100 RANDOM ten-coin portfolios a year (2025, 2026) of donchian_bands_test.py.
WINNER    the highest profit on the live ten over the whole year. Found with hindsight, so it is tested:
MARKS     1. the winner beats live in both halves of the year, on the live ten
          2. chosen on one half of the live ten, the best combination beats live in the other half, both ways
          3. chosen on one random year, the best combination beats live in the other year, both ways
          4. the winner makes money on the random portfolios, on average, in 2025 and in 2026
          5. t of the winner's monthly difference to live on the live ten is at least 3.8 (about 642 variants)
LIMITS    as in donchian_bands_test.py.

Run from the repo root (backtest only, no .env, no network; the folder holds about 1 GB of temporary trades):
    venv/bin/python scratch/donchian_grid_test.py <temporary folder>
"""

import itertools
import pickle
import re
import sys
import textwrap
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

sys.path.insert(0, "scratch")
import donchian_bands_test as bands  # sets UTC, no .env
import donchian_binance_test as base
import loss_pause_test as lpt
from donchian_bands_test import Original, tstat, usd
from loss_pause_test import END, LIVE, cut, ts
from sip_test import SPLIT, START, random_plans, simulate

import numpy as np
import pandas as pd

import strategies.donchian_strategy as ds

GRID = list(itertools.product((9, 20, 30, 55), (5, 9, 20), (9, 20, 30, 55), (5, 9, 20)))
NOW = (20, 9, 9, 20)
KEEP = ("type", "status", "entry_time", "exit_time", "entry_price", "exit_price", "entry_atr", "exit_pct")
name = lambda c: f"{c[0]}/{c[1]} | {c[2]}/{c[3]}"


def fast_loop():
    """The four-band loop reading numpy values instead of .iloc: same numbers, less time."""
    src = bands.four_band_source()
    src = re.sub(r"\.iloc\[(i(?:-1)?)\]", r".to_numpy()[\1]", src)
    scope = dict(vars(ds))
    exec(src, scope)
    return scope["run_backtest"]


class Fast(Original):
    bands = NOW
    run_backtest = fast_loop()


def coin_job(args):
    """All combinations for one coin; trades go to disk because 144 x 200 coins do not fit in memory."""
    symbol, tf, folder = args
    seen = []
    lpt.run_piece = lambda raw, tf: seen.append(raw) or []
    shell = lpt.batch((symbol, tf))
    pickle.dump(shell, open(f"{folder}/{symbol}_{tf}.pkl", "wb"))
    if not seen:
        return
    raw, real = seen[0], base.apply_heikin_ashi
    ha = real(raw)
    base.apply_heikin_ashi, base.DonchianChannelStrategy = (lambda _: ha), Fast
    try:
        for i, c in enumerate(GRID):
            Fast.bands = c
            trades = cut({**shell, "raw_trades": base.run_piece(raw, tf)}, ts("2025-01-01"), END)["raw_trades"]
            pickle.dump([tuple(t.get(k) for k in KEEP) for t in trades], open(f"{folder}/{symbol}_{tf}_{i}.pkl", "wb"))
        if (symbol, tf) in LIVE:  # the fast loop must equal the original strategy
            for c, live_exit in ((NOW, 9), ((20, 20, 20, 20), 20)):
                Fast.bands, base.DonchianChannelStrategy = c, Fast
                mine = base.run_piece(raw, tf)
                plain = type("Plain", (Original,), {"__init__": lambda s, p=live_exit: (Original.__init__(s), s.__dict__.update(enter_period=20, exit_period=p, short_exit_period=20))[0]})  # fmt: skip
                base.DonchianChannelStrategy = plain
                other = base.run_piece(raw, tf)
                assert mine and [[t.get(k) for k in KEEP] for t in mine] == [[t.get(k) for k in KEEP] for t in other]
    finally:
        base.apply_heikin_ashi = real


def combo_job(args):
    """Live ten (year and halves) and all random portfolios for one combination."""
    i, plans, folder = args
    B = {}
    for s, tf in {p for plan in plans for p in plan[3]} | set(LIVE):
        b = pickle.load(open(f"{folder}/{s}_{tf}.pkl", "rb"))
        path = Path(f"{folder}/{s}_{tf}_{i}.pkl")
        rows = pickle.load(open(path, "rb")) if path.exists() else []
        b["raw_trades"] = [{k: v for k, v in zip(KEEP, r) if v is not None} for r in rows]
        B[s, tf] = b
    out = dict(combo=GRID[i])
    for key, a, b in (("year", START, END), ("h1", START, SPLIT), ("h2", SPLIT, END)):
        r, t = simulate([cut(B[p], a, b) for p in LIVE], a, b)
        t["pct"] = 100 * t.pnl / t.wallet
        out |= {key: r["return_pct"], key + "_fall": r["max_dd_pct"]}
        if key == "year":
            out |= dict(trades=len(t), won=100 * (t.pnl > 0).mean(), avg=t.pct.mean(), t=bands.month_t(t), best2=t.pnl.sum() - t.pnl.nlargest(2).sum())  # fmt: skip
            out |= {s.lower() + "s": t[t.side == s].pnl.sum() for s in ("LONG", "SHORT")}
            out["table"], out["months"] = bands.table(t), t.groupby(t.entry.dt.strftime("%Y-%m")).pct.sum()
    for year in (2025, 2026):
        R = []
        a, b = next((p[1], p[2]) for p in plans if p[0] == year)
        ready = {p: cut(x, a, b) for p, x in B.items()}
        for plan in plans:
            if plan[0] == year:
                r, t = simulate([ready[p] for p in plan[3]], a, b)
                R.append((r["return_pct"], r["max_dd_pct"], (100 * t.pnl / t.wallet).mean(), len(t)))
        m = np.array(R)
        out |= {f"r{year}": m[:, 0].mean(), f"r{year}_fall": m[:, 1].mean(), f"r{year}_avg": m[:, 2].mean(), f"r{year}_n": m[:, 3].mean(), f"r{year}_won": 100 * (m[:, 0] > 0).mean()}  # fmt: skip
    return out


def main():
    folder = Path(sys.argv[1])
    folder.mkdir(parents=True, exist_ok=True)
    if not (folder / "result.pkl").exists():
        plans = random_plans()
        pairs = sorted({p for plan in plans for p in plan[3]} | set(LIVE))
        print(len(GRID), "combinations,", len(pairs), "coin and timeframe pairs", flush=True)
        with ProcessPoolExecutor(10) as pool:
            list(pool.map(coin_job, [(*p, str(folder)) for p in pairs]))
            print("CHECK fast loop equals the original strategy on the live ten", flush=True)
            d = pd.DataFrame(pool.map(combo_job, [(i, plans, str(folder)) for i in range(len(GRID))]))
        d.to_pickle(folder / "result.pkl")
    d = pd.read_pickle(folder / "result.pkl")  # delete it to run everything again
    d.index = d.combo.map(name)
    now = d.loc[name(NOW)]
    assert abs(now.year - 496) < 1 and abs(now.r2025 + 73.97) < 0.1, "live rules must repeat the earlier result"
    cols = ["year", "year_fall", "trades", "won", "avg", "t", "longs", "shorts", "best2", "h1", "h1_fall", "h2", "h2_fall", "r2025", "r2026", "r2025_avg", "r2026_avg"]  # fmt: skip
    pd.set_option("display.width", 250)
    d = d.sort_values("year", ascending=False)
    d["rank"] = range(1, len(d) + 1)
    print("\nTOP 10 on the live ten (hindsight)\n" + d[["rank"] + cols].head(10).round(3).to_string())
    print("\nLIVE, MIRROR, 20/20\n" + d.loc[[name(c) for c in (NOW, (20, 9, 20, 9), (20,) * 4)], ["rank"] + cols].round(3).to_string())  # fmt: skip
    print("\nBOTTOM 3\n" + d[["rank"] + cols].tail(3).round(3).to_string())
    print("\nSPREAD\n" + d[["year", "h1", "h2", "r2025", "r2026"]].describe().round(1).to_string())
    print("rank correlation: halves", round(d.h1.rank().corr(d.h2.rank()), 2), "| random years", round(d.r2025.rank().corr(d.r2026.rank()), 2), "| live ten and random 2026", round(d.year.rank().corr(d.r2026.rank()), 2))  # fmt: skip
    for k, label in enumerate(("long entry", "long exit", "short entry", "short exit")):
        g = d.groupby(d.combo.str[k])[["year", "h1", "h2", "r2025", "r2026", "r2025_avg", "r2026_avg"]].mean()
        print(f"\nAVERAGE by {label}\n" + g.round(3).to_string())

    held = {}
    for a, b in (("h1", "h2"), ("h2", "h1"), ("r2025", "r2026"), ("r2026", "r2025")):
        pick = d[a].idxmax()
        held[a] = d.at[pick, b] > now[b]
        print(f"chosen on {a}: {pick} ({d.at[pick, a]:+.0f}%, live {now[a]:+.0f}%) -> {b} {d.at[pick, b]:+.0f}%, live {now[b]:+.0f}%, place {int((d[b] > d.at[pick, b]).sum()) + 1} of {len(d)}; top 10 of {a} average {d.loc[d[a].nlargest(10).index, b].mean():+.0f}%, all {d[b].mean():+.0f}%")  # fmt: skip
    w = d.iloc[0]
    diff = w.months.sub(now.months, fill_value=0)
    print(f"\nWINNER {w.name}: monthly difference to live {diff.round(1).to_dict()} t {tstat(diff):.2f}")
    print(w.table.to_string(formatters=bands.SHOW))
    best = d.r2025.add(d.r2026).idxmax()
    print("best on random coins, both years:\n" + d.loc[[best], ["rank"] + cols].round(3).to_string())
    print("random: combinations with an average profit", int((d.r2025 > 0).sum()), "in 2025,", int((d.r2026 > 0).sum()), "in 2026")
    marks = [w.h1 > now.h1 and w.h2 > now.h2, held["h1"] and held["h2"], held["r2025"] and held["r2026"], w.r2025 > 0 and w.r2026 > 0, tstat(diff) >= 3.8]  # fmt: skip
    print("MARKS", [bool(x) for x in marks])


if __name__ == "__main__":
    main()
