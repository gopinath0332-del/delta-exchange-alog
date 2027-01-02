#!/usr/bin/env python3
"""Add newly listed Delta coins with good volume to the Donchian portfolio? Plan fixed 2027-01-02 before any result.

RULE      Coins whose first trade on Delta is on or after 1 July 2024 (older ones are Delta's start-up batch). Decide
          once, 30 days after the first trade: join if the average dollar volume of days 16 to 30 is at least $500k a
          day. New entries for the next 180 days, then out (an open trade runs to its exit). Delisted coins stay in, live
          coins stay in when the rule picks them, ORDERUSD left out (bad price).
MAIN      2h, $500k. Neighbours: 1h, and $200k and $1M, so 6 versions (about 648 variants tried on this data).
TRADING   config/settings.yaml as it is (long 9/9, short 9/20). Fees, slippage, funding and volume limit included.
DATA      Delta 1h candles and hourly funding to 25 December 2026.
          ALONE   each coin on its own $1,000 wallet, trades pooled.
          WALLET  one $1,000 wallet from 1 January 2025, at most 10 coins; a coin joins only if a slot is free that day.
CONTROLS  thin    new coins that miss the volume limit, same windows: does volume help?
          older   every picked coin replaced by a random coin listed more than 180 days that passes the same volume limit
                  on the same day, same window, 200 draws: does being new help? Windows without an older coin are left out
                  on both sides.
MARKS     on the main version
          1. average trade above zero after costs     2. t at least 3.8, trades grouped by entry month
          3. in profit in both halves (split 1 January 2026)     4. in profit without its best 3 coins
          5. average trade beats 95% of the older draws     6. all 6 versions have an average trade above zero
ADDED     after the first run: an optional wallet size. At $1,000 the smallest order (2 contracts) is larger than the
          intended size on some coins (AKE: one trade made 178% of the wallet), which distorts that run.
          Also, not evidence: the 2h $1M version by half, side and wallet, because it came out best.
INFO      live ten with 3 new-coin slots, 25 December 2025 on. The ten were picked with hindsight, so not evidence.
LIMITS    Coins move together. Worst fall is on closed trades. The strategy may already be in a trade on the joining day;
          then the test waits for the next entry. About two years, mostly falling.

Run from the repo root (no .env, no network):  venv/bin/python scratch/new_listings_test.py [WALLET, default 1000]
"""

import sys
from concurrent.futures import ProcessPoolExecutor

sys.path.insert(0, "scratch")
import donchian_binance_test as base  # sets UTC, no .env
from donchian_top10_test import job as tf_job
from donchian_bands_test import SHOW, month_t, sides, table, usd
from loss_pause_test import CANDLES, DAY, END, LIVE, P, RM, batch, ct, cut, load, seconds, ts
from sip_test import START, simulate

import numpy as np
import pandas as pd

WAIT, HOLD, SPLIT = 30 * DAY, 180 * DAY, ts("2026-01-01")
W = float(sys.argv[1]) if len(sys.argv) > 1 else 1000.0
LIMITS, TFS, MAIN = (200e3, 500e3, 1e6), ("1h", "2h"), ("2h", 500e3)


def pooled(items):
    """Trades of each coin alone on $1,000. items: [(batch, windows)]; a coin appears once, windows do not overlap."""
    out = []
    for b, windows in items:
        raw = [t for a, e in windows for t in cut(b, a, e)["raw_trades"]]
        if raw:
            out.append(simulate([{**b, "raw_trades": raw}], windows[0][0], END, wallet=W)[1])
    t = pd.concat([x for x in out if len(x)], ignore_index=True)
    t["pct"] = 100 * t.pnl / t.wallet
    return t


def legs(task):
    """% of wallet of each trade and its entry time, sized on a fresh wallet: enough for the random draws."""
    t = pooled([(task, [(0, END)])]) if task["raw_trades"] else None
    if t is None:
        return task["symbol"], task["timeframe"], np.array([]), np.array([])
    sec = base.SEC[task["timeframe"]]
    return task["symbol"], task["timeframe"], np.array([e.timestamp() + sec for e in t.entry]), t.pct.to_numpy()


def line(name, t):
    by = t.groupby("symbol").pnl.sum()
    print(f"{name:20}{by.size:4} coins{len(t):6} trades won {(t.pnl > 0).mean():.1%} avg {t.pct.mean():+.3f}% of wallet t {month_t(t):+.2f} | total {usd(t.pnl.sum())}, per coin {usd(by.mean())}, median {usd(by.median())}, {(by > 0).mean():.0%} in profit | without best 2 trades {usd(t.pnl.sum() - t.pnl.nlargest(2).sum())}, best 3 coins {usd(by.sum() - by.nlargest(3).sum())}")  # fmt: skip


def slots(coins, first, n, start, end=END):
    """Coins in the order of their joining day; one joins only if fewer than n are active."""
    active, out = [], []
    for s in sorted(coins, key=first.get):
        a = first[s] + WAIT
        if not start <= a < end:
            continue
        active = [e for e in active if e > a]
        if len(active) < n:
            active.append(a + HOLD)
            out.append((s, a, min(a + HOLD, end)))
    return out


def wallet_line(name, batches, a, b, wallet=None):
    r, t = simulate(batches, a, b, wallet=wallet or W)
    t["pct"] = 100 * t.pnl / t.wallet
    print(f"{name:34}{usd(r['net_pnl'])} ({r['return_pct']:+.0f}%) worst fall {r['max_dd_pct']:.1f}% | {t.symbol.nunique()} coins {len(t)} trades won {(t.pnl > 0).mean():.1%} avg {t.pct.mean():+.3f}% t {month_t(t):+.2f} | without best 2 {usd(t.pnl.sum() - t.pnl.nlargest(2).sum())} | cut by volume {r['volume_capped_entries']}, no margin {r['skipped_entries']}")  # fmt: skip
    return t


def main():
    coins = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    first, daily = {}, {}
    for s in coins:
        raw = load(s)
        if len(raw):
            first[s] = int(raw.time.iloc[0])
            raw["usd"] = raw.volume * raw.close * ct.get_contract_value(s)
            daily[s] = raw[["time", "usd"]].set_index("time").usd
    last = {s: int(daily[s].index[-1]) for s in first}
    vol = lambda s, t: daily[s][(daily[s].index >= t - 15 * DAY) & (daily[s].index < t)].sum() / 15
    new = [s for s in first if first[s] >= ts("2024-07-01") and first[s] + WAIT < min(END, last[s])]
    v30 = {s: vol(s, first[s] + WAIT) for s in new}
    window = {s: (first[s] + WAIT, min(first[s] + WAIT + HOLD, END)) for s in new}
    stock = set(P[P.description.fillna("").str.contains("bStock|xStock|tokeni[sz]ed|SLVON|Oil Fund", case=False)].symbol)
    print(f"{sum(f >= ts('2024-07-01') for f in first.values())} coins listed since July 2024, {len(new)} with 30 days of history")
    with ProcessPoolExecutor(10) as pool:
        tasks = [(s, tf) for tf in TFS for s in first]
        B = dict(zip(tasks, pool.map(batch, tasks, chunksize=4)))
        quick = {(s, tf): (e, p) for s, tf, e, p in pool.map(legs, B.values(), chunksize=4)}
        live = [b for b, _ in pool.map(tf_job, LIVE)]
    r = simulate([cut(B["ZECUSD", "2h"], START, END)], START, END)
    print(f"HARNESS ZEC 2h {len(r[1])} trades {usd(r[0]['net_pnl'])} (donchian_top10_results.md: see ZEC row)")

    alone, averages = {}, {}
    for tf in TFS:
        for limit in LIMITS:
            print(f"\n===== {tf}, {usd(limit, False)} a day =====")
            good = [s for s in new if v30[s] >= limit]
            full = sum(window[s][0] + HOLD <= END for s in good)
            print(f"{len(good)} picked, {full} with the full 180 days")
            t = alone[tf, limit] = pooled([(B[s, tf], [window[s]]) for s in good])
            line("NEW, good volume", t)
            line("NEW, thin", pooled([(B[s, tf], [window[s]]) for s in new if v30[s] < limit]))
            averages[tf, limit] = t.pct.mean()
            # older coins on the same days
            inside = lambda s, a, e: quick[s, tf][1][(quick[s, tf][0] >= a) & (quick[s, tf][0] < e)]
            use, pools = [], []
            for s in good:
                a, e = window[s]
                pool_ = [o for o in first if first[o] < a - 180 * DAY and last[o] > a and vol(o, a) >= limit]
                if pool_:
                    use.append(s)
                    pools.append([inside(o, a, e) for o in pool_])
            mine = np.concatenate([inside(s, *window[s]) for s in use]).mean()
            rng = np.random.default_rng(20270102)
            draws = np.array([np.concatenate([p[rng.integers(len(p))] for p in pools]).mean() for _ in range(200)])
            beat = (mine > draws).mean()
            print(f"OLDER, same volume    {len(use)} windows, {np.median([len(p) for p in pools]):.0f} older coins to choose from: new {mine:+.3f}%, older average {draws.mean():+.3f}%, new beats {beat:.0%} of 200 draws")
            if (tf, limit) == MAIN:
                main_beat = beat

    t = alone[MAIN]
    big = {}
    for s in (s for s in new if v30[s] >= MAIN[1]):
        q = {x["entry_time"]: float(x["entry_price"]) for x in cut(B[s, "2h"], *window[s])["raw_trades"]}
        n = sum(2 * p * ct.get_contract_value(s) / 5 > RM.fractional_margin_cap * W for p in q.values())
        if n:
            big[s] = n
    print(f"\nSMALLEST ORDER above the 7% margin cap on a {usd(W, False)} wallet: {sum(big.values())} entries, {big}")
    print("\n===== MAIN VERSION IN DETAIL =====\n" + sides(t))
    for name, key in (("year", t.entry.dt.year), ("half", np.where(t.entry < pd.Timestamp("2026-01-01"), "before 2026", "2026")), ("kind", np.where(t.symbol.isin(stock), "tokenised stock/commodity", "crypto"))):
        for k, g in t.groupby(key):
            print(f"{name} {k}: {g.symbol.nunique()} coins {len(g)} trades avg {g.pct.mean():+.3f}% total {usd(g.pnl.sum())}")
    lives = {s for s, _ in LIVE}
    line("without live ten", t[~t.symbol.isin(lives)])
    print("live coins picked by the rule:", sorted(set(t.symbol) & lives))
    d = table(t)
    print("TOP 10 (hindsight)\n" + d.head(10).to_string(formatters=SHOW) + "\nWORST 5\n" + d.tail(5).to_string(formatters=SHOW))
    every = pd.concat(alone[tf, 500e3] for tf in TFS)
    print("TOP 10 of 1h and 2h (hindsight)\n" + table(every).head(10).to_string(formatters=SHOW))

    print(f"\n===== ONE {usd(W, False)} WALLET, at most 10 new coins =====")
    begin = ts("2025-01-01")
    good = [s for s in new if v30[s] >= MAIN[1]]
    for tf in TFS:
        plan = slots(good, first, 10, begin)
        bs = [cut(B[s, tf], a, e) for s, a, e in plan]
        for name, a, b in (("all", begin, END), ("2025", begin, SPLIT), ("2026", SPLIT, END)):
            x = wallet_line(f"{tf} {name}, {len(plan)} coins", [cut(q, a, b) for q in bs], a, b)
            if name == "all":
                print("   " + sides(x))

    print("\n===== ADDED AFTER THE FIRST RUN: 2h, $1M =====")
    x = alone["2h", 1e6]
    print(sides(x))
    for k, g in x.groupby(np.where(x.entry < pd.Timestamp("2026-01-01"), "before 2026", "2026")):
        line(k, g)
    line("without live ten", x[~x.symbol.isin(lives)])
    bs = [cut(B[s, "2h"], a, e) for s, a, e in slots([s for s in new if v30[s] >= 1e6], first, 10, begin)]
    for name, a, b in (("all", begin, END), ("2025", begin, SPLIT), ("2026", SPLIT, END)):
        wallet_line(f"2h $1M {name}, {len(bs)} coins", [cut(q, a, b) for q in bs], a, b)

    print("\n===== INFO: LIVE TEN PLUS 3 NEW-COIN SLOTS (ten picked with hindsight) =====")
    ten = [cut(b, START, END) for b in live]
    extra = [cut(B[s, "2h"], a, e) for s, a, e in slots([s for s in good if s not in lives], first, 3, START)]
    print("slots:", [b["symbol"] for b in extra])
    size = RM.risk_pct_per_trade, RM.fractional_margin_cap
    for name, bs, k in (("live ten", ten, 1), ("+ 3 slots, same size", ten + extra, 1), ("+ 3 slots, all sizes x 10/13", ten + extra, 10 / 13)):  # fmt: skip
        RM.risk_pct_per_trade, RM.fractional_margin_cap = (v * k for v in size)
        wallet_line(name, bs, START, END, 1000.0)
    RM.risk_pct_per_trade, RM.fractional_margin_cap = size

    by = t.groupby("symbol").pnl.sum()
    half = t.groupby(t.entry < pd.Timestamp("2026-01-01")).pnl.sum()
    print("\nMARKS", [bool(x) for x in (t.pct.mean() > 0, month_t(t) >= 3.8, (half > 0).all() and len(half) == 2, by.sum() > by.nlargest(3).sum(), main_beat >= 0.95, min(averages.values()) > 0)])  # fmt: skip

    print("\nRECENT: listed in the last 210 days, $500k a day or more over the last 15 days (not a recommendation)")
    for s in sorted((s for s in first if first[s] > END - 210 * DAY and last[s] > END - 2 * DAY), key=lambda s: -vol(s, END)):
        if vol(s, END) >= 500e3:
            print(f"  {s[:-3]:10} first trade {pd.Timestamp(first[s], unit='s').date()} {usd(vol(s, END), False):>14} a day{' (stock/commodity token)' if s in stock else ''}{' LIVE' if s in lives else ''}")  # fmt: skip


if __name__ == "__main__":
    main()
