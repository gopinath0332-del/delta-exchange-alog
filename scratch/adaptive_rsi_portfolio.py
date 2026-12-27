#!/usr/bin/env python3
"""Adaptive RSI beside the live strategies in one $1,000 wallet. Plan fixed 2026-12-27 before any result here.

BASELINE  The live strategies as in config/settings.yaml: Donchian on ten coins (5x) and EMA trend on VVV (2x).
ADDED     strategies/adaptive_rsi_strategy.py, rules unchanged from the Research project, on coins no live strategy uses:
          ETH; ADA; ETH and ADA; every coin that passes its $1 million a day rule. ADA was named after seeing that it did
          best, so its result is hindsight. ETH was named by the user after seeing single-coin results too.
SIZE      The live formula for all: 1.5% risk over 2 x ATR, at most 7% of the wallet as margin, 80% for all trades together.
          Adaptive RSI at 2x (at most 14% of the wallet a trade, near the 10% first tested). 5x is information only.
COSTS     The repo's: 0.05% fee, 0.10% slippage a side plus size impact, hourly funding, 5% of candle volume.
DATA      Delta 1h candles and funding, 2h and 4h built from them. Adaptive RSI and EMA trend warm up on all history.
PERIOD    Entries from 25 December 2025 to 25 December 2026. Most live coins have no earlier data.
MARKS     For each addition, against the live strategies alone:
          1. the wallet ends higher and the worst drop is not larger
          2. return / worst drop is better for entries before and from 1 July 2026, each run from $1,000
          3. adaptive RSI's own trades make money in both halves
          4. return / worst drop beats 95% of 300 copies with the same adaptive trades moved in time
             (same sides and holding times, wrapped round, same stop rule, priced at the new dates)
          5. t of the daily difference in wallet growth at least 3.8 (about 470 variants were tried on this data before)
LIMITS    The live coins were picked with hindsight, so the baseline is far too good. The adaptive rule was already tested on
          these dates, so nothing here is unseen. Worst drop is on closed trades, as in the engine.
INFORMATION: 5x, fixed 30/70 levels, and adaptive RSI alone from July 2024 on. It cannot change the marks.

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/adaptive_rsi_portfolio.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime

sys.path.insert(0, "scratch")
from loss_pause_test import CANDLES, FUNDING, LIVE, SEC, P, batch, ct, cut, run, seconds, ts  # sets UTC, no .env

import numpy as np
import pandas as pd

from backtest.market_costs import MarketCosts
from strategies.adaptive_rsi_strategy import AdaptiveRSIStrategy
from strategies.ema_trend_strategy import EMATrendStrategy

SEC["4h"] = 14400
START, SPLIT, END, WALLET, COPIES, BAR = ts("2025-12-25"), ts("2026-07-01"), ts("2026-12-26"), 1000.0, 300, 3.8
NOT_COINS = "SLVON PAXG SPYX QQQX CRCLX COINX NVDAX TSLAX AMZNX AAPLX METAX GOOGLX".split()
WORDS = "stock|gold|silver|oil|etf|fund |s&p|nasdaq|equity|share|index|ounce"
TAKEN = {s for s, _ in LIVE} | {"VVVUSD"}
COINS = [s for s, text in zip(P.symbol, P.description.fillna(""))
         if s.removesuffix("USD") not in NOT_COINS and not pd.Series([text]).str.contains(WORDS, case=False)[0]]  # fmt: skip
label = lambda t: datetime.fromtimestamp(int(t)).strftime("%d-%m-%y %H:%M")


def four_hours(symbol):
    """4h candles from the first week with trading every day, as in the Research test."""
    d = pd.read_csv(CANDLES / f"{symbol}_1h.csv").drop_duplicates("time").sort_values("time")
    d = d[d.time <= d.time[d.volume > 0].max()].copy()
    d["low"] = d.low.where(d.low > 0)  # two known bad candles
    traded = d.groupby(d.time // 86400).volume.sum() > 0
    full = np.flatnonzero(traded.rolling(7).sum() == 7)
    if not len(full):
        return d.iloc[:0]
    d = d[d.time >= traded.index[full[0] - 6] * 86400]
    how = dict(open="first", high="max", low="min", close="last", volume="sum")
    return d.groupby(d.time // 14400 * 14400).agg(how).reset_index()


def costs_of(symbol, candles):
    costs = MarketCosts.build(symbol, candles, None, ct.get_contract_value(symbol))
    path = FUNDING / f"{symbol}_1h.csv"
    if path.exists():
        f = pd.read_csv(path).sort_values("time")
        funded = MarketCosts(f.time.to_numpy(float), f.funding_rate_pct_8h.to_numpy(float) / 800)
        costs.funding_times, costs._prefix = funded.funding_times, funded._prefix
    return costs


def rsi_batch(task):
    symbol, shift = task
    c = four_hours(symbol)
    s = AdaptiveRSIStrategy(symbol, ct.get_contract_value(symbol), level_shift=shift)
    s.run_backtest(c)
    return dict(symbol=symbol, timeframe="4h", leverage=2, enable_partial_tp=False, stop_loss_pct=None,
                raw_trades=s.trades, market_costs=costs_of(symbol, c)), c  # fmt: skip


def vvv_batch():
    """The live EMA trend rules; the engine sizes it with a 16-candle ATR, as earlier tests here did."""
    c = four_hours("VVVUSD")
    s = EMATrendStrategy("VVVUSD")
    s._suppress_persistence = True
    s._save_to_disk = lambda: None  # a backtest must not touch the live bot's saved state
    s.run_backtest(c)
    if s.active_trade:
        s.trades.append({**s.active_trade, "exit_time": label(c.time.iloc[-1]), "exit_price": float(c.close.iloc[-1]), "status": "CLOSED"})  # fmt: skip
    prev = c.close.shift()
    atr = pd.concat([c.high - c.low, (c.high - prev).abs(), (c.low - prev).abs()], axis=1).max(axis=1).ewm(span=16, adjust=False).mean()
    atr = dict(zip(map(label, c.time), atr))
    trades = [{**t, "entry_atr": atr[t["entry_time"]]} for t in s.trades]
    return dict(symbol="VVVUSD", timeframe="4h", leverage=2, enable_partial_tp=False, stop_loss_pct=None,
                raw_trades=trades, market_costs=costs_of("VVVUSD", c))  # fmt: skip


class Log:
    """Notes every closed trade; blocks nothing."""

    def __init__(self):
        self.rows = []

    def allows(self, seg, wallet):
        return True

    def on_close(self, seg, pnl, wallet):
        self.rows.append((seg["dt_exit"], seg["symbol"], seg["type"], pnl, wallet))


def simulate(batches):
    log = Log()
    r = run(batches, WALLET, log)
    return r, pd.DataFrame(log.rows, columns="time symbol side pnl wallet".split())


def ratio(r):
    return r["return_pct"] / max(r["max_dd_pct"], 1e-9)


def growth(rows, start, end):
    """Daily growth of the wallet, on closed trades."""
    days = pd.date_range(pd.Timestamp(start, unit="s"), pd.Timestamp(end, unit="s"), freq="D", inclusive="left")
    value = rows.set_index("time").wallet.resample("D").last() if len(rows) else pd.Series(dtype=float)
    return np.log(value.reindex(days).ffill().fillna(WALLET)).diff().fillna(np.log(value.get(days[0], WALLET) / WALLET))


def tstat(x):
    return x.mean() / x.std() * np.sqrt(len(x)) if x.std() else 0.0


def moved(b, candles, shift, start=START, end=END):
    """The same trades ``shift`` seconds later, wrapped round the period, stopped and priced at the new dates."""
    t, o, h, l = (candles[k].to_numpy() for k in ("time", "open", "high", "low"))
    out, span = [], end - start
    for x in b["raw_trades"]:
        a, z = seconds(x["entry_time"]), seconds(x["exit_time"])
        i = int(np.searchsorted(t, start + (a - start + shift) % span))
        j = i + int((z - a) // 14400)
        if i < 14 or j + 1 >= len(t):
            continue
        side, entry, atr = 1 if x["type"] == "LONG" else -1, o[i + 1], (h[i - 13 : i + 1] - l[i - 13 : i + 1]).mean()
        stop = entry - side * 3 * atr
        hit = np.flatnonzero(l[i + 1 : j + 1] <= stop if side > 0 else h[i + 1 : j + 1] >= stop)
        price = o[j + 1]
        if len(hit):
            j = i + 1 + int(hit[0])
            price = min(o[j], stop) if side > 0 else max(o[j], stop)
        out.append(dict(type=x["type"], entry_time=label(t[i]), entry_price=entry, entry_atr=atr, exit_time=label(t[j]), exit_price=price, status="CLOSED"))
    return {**b, "raw_trades": sorted(out, key=lambda x: seconds(x["entry_time"]))}


def moved_job(args):
    live, added, shift = args
    r = run(live + [moved(b, c, shift) for b, c in added], WALLET)
    return ratio(r), r["return_pct"], r["max_dd_pct"]


def show(name, r, rows, mine):
    own = rows[rows.symbol.isin(mine)]
    text = f"{name:28} wallet ${r['final_wallet']:8,.0f}  {r['return_pct']:+7.1f}%  worst drop {r['max_dd_pct']:4.1f}%  ratio {ratio(r):6.2f}  skipped {r['skipped_entries']:3} thin {r['volume_skipped_entries']:3}"
    if len(own):
        text += f" | adaptive: {len(own):3} trades, won {(own.pnl > 0).mean():.0%}, ${own.pnl.sum():+,.0f}, avg ${own.pnl.mean():+.2f}"
    print(text)


def self_check():
    c = pd.DataFrame(dict(time=START + 14400 * np.arange(200), open=100.0 + np.arange(200), high=101.0 + np.arange(200), low=99.0 + np.arange(200)))
    x = dict(type="LONG", entry_time=label(c.time[20]), exit_time=label(c.time[25]))
    t = moved(dict(raw_trades=[x]), c, 10 * 14400)["raw_trades"][0]
    assert (t["entry_price"], t["exit_price"]) == (131, 136) and t["exit_time"] == label(c.time[35])
    t = moved(dict(raw_trades=[{**x, "type": "SHORT", "exit_time": label(c.time[30])}]), c, 0)["raw_trades"][0]
    assert t["entry_price"] == 121 and t["exit_price"] == 127 and t["exit_time"] == label(c.time[26])  # stop: 3 x ATR of 2
    rows = pd.DataFrame(dict(time=[pd.Timestamp(START, unit="s"), pd.Timestamp(START + 3 * 86400, unit="s")], wallet=[1100.0, 1210.0]))
    assert np.allclose(np.exp(growth(rows, START, START + 5 * 86400)), [1.1, 1, 1, 1.1, 1])


def main():
    self_check()
    free = [s for s in COINS if s not in TAKEN and (CANDLES / f"{s}_1h.csv").exists()]
    with ProcessPoolExecutor(8) as pool:
        live_all = list(pool.map(batch, LIVE)) + [vvv_batch()]
        made = dict(zip(free, pool.map(rsi_batch, [(s, 10.0) for s in free], chunksize=8)))
        flat = dict(zip(free, pool.map(rsi_batch, [(s, 0.0) for s in free], chunksize=8)))
        live = [cut(b, START, END) for b in live_all]
        r, _ = simulate(live[:-1])
        print(f"Donchian ten alone: {r['return_pct']:+.0f}%, worst drop {r['max_dd_pct']:.1f}% (loss_pause_results.md has +496%, 20.1%)")
        base, base_rows = simulate(live)
        base_day = growth(base_rows, START, END)
        halves = [(START, SPLIT), (SPLIT, END)]
        base_half = [simulate([cut(b, *h) for b in live_all])[0] for h in halves]
        show("LIVE ALONE", base, base_rows, [])
        print("  halves", [f"{x['return_pct']:+.0f}%, drop {x['max_dd_pct']:.1f}%" for x in base_half])
        sets = {"ETH": ["ETHUSD"], "ADA": ["ADAUSD"], "ETH and ADA": ["ETHUSD", "ADAUSD"], "every liquid coin": free}
        rng = np.random.default_rng(20261227)
        for name, coins in sets.items():
            added = [(cut(made[s][0], START, END), made[s][1]) for s in coins]
            added = [(b, c) for b, c in added if b["raw_trades"]]
            r, rows = simulate(live + [b for b, _ in added])
            print()
            show("LIVE + " + name, r, rows, coins)
            half = [simulate([cut(b, *h) for b in live_all + [made[s][0] for s in coins]]) for h in halves]
            own = [x[x.symbol.isin(coins)].pnl.sum() for _, x in half]
            day = growth(rows, START, END)
            shifts = rng.uniform(0.02, 0.98, COPIES) * (END - START) // 14400 * 14400
            m = np.array(list(pool.map(moved_job, [(live, added, s) for s in shifts], chunksize=5)))
            beat, t = (ratio(r) > m[:, 0]).mean(), tstat(day - base_day)
            mine = rows[rows.symbol.isin(coins)]
            by_day = lambda x: x.groupby(x.time.dt.floor("D")).pnl.sum().reindex(base_day.index, fill_value=0)
            marks = [r["final_wallet"] > base["final_wallet"] and r["max_dd_pct"] <= base["max_dd_pct"],
                     all(ratio(h[0]) > ratio(b) for h, b in zip(half, base_half)), min(own) > 0, beat >= 0.95, t >= BAR]  # fmt: skip
            print(f"  marks {[bool(x) for x in marks]}  halves {[f'{h[0]['return_pct']:+.0f}%, drop {h[0]['max_dd_pct']:.1f}%' for h in half]}  own profit by half {[f'${x:+.0f}' for x in own]}")
            print(f"  beats {beat:.0%} of moved copies (median {np.median(m[:, 1]):+.0f}%, drop {np.median(m[:, 2]):.1f}%)  t of difference {t:.2f}  daily correlation with live {by_day(mine).corr(by_day(rows[~rows.symbol.isin(coins)])):+.2f}")
            print(f"  longs ${mine[mine.side == 'LONG'].pnl.sum():+.0f}, shorts ${mine[mine.side == 'SHORT'].pnl.sum():+.0f}, worst trade ${mine.pnl.min():+.0f}, live strategies' own profit ${rows[~rows.symbol.isin(coins)].pnl.sum():+,.0f} against ${base_rows.pnl.sum():+,.0f} alone, most margin in use ${r['max_locked_margin']:,.0f}")
            if len(coins) > 2:
                g = mine.groupby("symbol").pnl
                top = pd.DataFrame(dict(trades=g.size(), won=g.apply(lambda x: (x > 0).mean()).round(2), avg=g.mean().round(2), profit=g.sum().round(1), without_best_2=g.apply(lambda x: x.sum() - x.nlargest(2).sum()).round(1)))
                print(f"  {len(top)} coins traded, {(top.profit > 0).sum()} in profit. TOP 10, 4h, picked after the test (hindsight), $ in this wallet\n", top.sort_values("profit", ascending=False).head(10).to_string())
            for what, extra in (("  info: at 5x", [{**b, "leverage": 5} for b, _ in added]), ("  info: fixed 30/70", [cut(flat[s][0], START, END) for s in coins])):
                x, y = simulate(live + extra)
                show(what, x, y, coins)
                if "5x" in what:
                    near = [3 * t["entry_atr"] / t["entry_price"] for b in extra for t in b["raw_trades"]]
                    print(f"    stop further than liquidation (about 15% to 17.5% away at 5x): {np.mean(np.array(near) > 0.15):.0%} of trades; at 2x (45%): {np.mean(np.array(near) > 0.45):.0%}")
        print("\nINFORMATION: adaptive RSI with no live strategies")
        for name, coins in sets.items():
            for begin in ("2024-07-01", "2025-12-25"):
                x, y = simulate([cut(made[s][0], ts(begin), END) for s in coins])
                show(f"{name}, from {begin}", x, y, coins)
        print("\nmissing funding files:", [s for s in free if made[s][0]["raw_trades"] and not made[s][0]["market_costs"].has_funding])


if __name__ == "__main__":
    main()
