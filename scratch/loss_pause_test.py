#!/usr/bin/env python3
"""Pause new entries after a daily loss or a drawdown. Plan fixed 2026-12-26 before any result.

RULES     Live Donchian rules, unchanged. Only new entries are blocked; open trades exit as usual.
          Losses count when a trade (or its partial exit) closes, at the close of that candle.
          daily     closed trades have lost 2% of the wallet since 00:00 UTC: no entries until 00:00 UTC
          drawdown  wallet 15% under its peak: no entries for 7 days, then the peak restarts there
                    (without a restart, a flat bot could never trade again)
          both      the two together
          2% and 15% are max_daily_loss and max_drawdown in config/settings.yaml.
          A blocked trade is missed completely; no later re-entry into the same move.
DATA      Delta 1h candles and hourly funding, 2h built from 1h, to 25 December 2026.
          LIVE TEN  settings.yaml coins, 25 December 2025 on, $3,800 (and $1,000 as information).
                    These coins were picked with hindsight, so profits here are too good.
          RANDOM    100 portfolios a year for 2025 and 2026: 10 random coins (4 on 1h, 6 on 2h, like live)
                    from the 60 most traded of the 90 days before the year, delisted coins included.
CONTROLS  moved    the same pauses, moved to other dates by one random shift (1,000 live, 20 per portfolio)
          smaller  no pauses, every trade scaled down until the worst drop is the same
MARKS     1. live ten: the worst drop falls by at least a fifth
          2. live ten: returns at least as much as "smaller"
          3. live ten: return / worst drop beats 95% of the moved pauses
          4. random: ends higher and drops less than the moved pauses, on average, in 2025 and in 2026
          All four: worth building. Everything under INFORMATION cannot change the verdict.
LIMITS    Worst drop is on closed trades, as in the engine. ORDERUSD left out (bad price).

Run from the repo root:  venv/bin/python scratch/loss_pause_test.py
"""

import heapq
import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "scratch")
from donchian_binance_test import RM, SEC, ct, run_piece, seconds, settings  # sets UTC, no .env

import numpy as np
import pandas as pd

from backtest.market_costs import MarketCosts
from backtest.portfolio_engine import SharedWalletPortfolioEngine

ROOT = Path("../backtest-data/crypto-futures")
CANDLES, FUNDING = ROOT / "delta_crypto_data_1H_from_2024", ROOT / "delta_funding_1H_from_2024"
DAY = 86400
P = pd.read_csv(CANDLES / "_products.csv")
ct._METADATA_CACHE = {
    r.symbol: {"contract_value": r.contract_value, "taker_commission_rate": r.taker_commission_rate}
    for r in P.itertuples()
}
LIVE = [
    (x["symbol"], x["timeframe"]) for x in settings["multi_coin"]["donchian_channel"]["symbols"]
]
RULES = {"daily": (0.02, None, 7), "drawdown": (None, 0.15, 7), "both": (0.02, 0.15, 7)}
ts = lambda text: int(datetime.strptime(text, "%Y-%m-%d").timestamp())
END = ts("2026-12-26")


class Pause:
    """Entry gate for SharedWalletPortfolioEngine. Uses only what is known when the entry happens."""

    def __init__(self, wallet, daily=None, drawdown=None, days=7):
        self.daily, self.drawdown, self.days = daily, drawdown, days
        self.wallet = self.peak = self.day_start = wallet
        self.day, self.day_until, self.dd_until = None, 0, 0
        self.waiting, self.windows, self.blocked, self.trades = [], [], set(), {}

    def allows(self, seg, wallet):
        now = seg["dt_entry"].timestamp() + SEC[seg["timeframe"]]  # labels are candle opens
        while self.waiting and self.waiting[0][0] <= now:
            self.settle(*heapq.heappop(self.waiting))
        self.trades[seg["trade_key"]] = [wallet, 0.0]
        if now < self.day_until or now < self.dd_until:
            self.blocked.add(seg["trade_key"])
            return False
        return True

    def on_close(self, seg, pnl, wallet):
        self.trades[seg["trade_key"]][1] += pnl
        heapq.heappush(self.waiting, (seg["dt_exit"].timestamp() + SEC[seg["timeframe"]], pnl))

    def settle(self, t, pnl):
        day = (t - 1) // DAY  # a candle closing at 00:00 belongs to the day before
        if day != self.day:
            self.day, self.day_start = day, self.wallet
        if self.dd_until and t >= self.dd_until:
            self.dd_until, self.peak = 0, self.wallet
        self.wallet += pnl
        self.peak = max(self.peak, self.wallet)
        if self.daily and self.day_start - self.wallet >= self.daily * self.day_start:
            if self.day_until != (day + 1) * DAY:
                self.day_until = (day + 1) * DAY
                self.windows.append((t, self.day_until))
        if (
            self.drawdown
            and not self.dd_until
            and self.peak - self.wallet >= self.drawdown * self.peak
        ):
            self.dd_until = t + self.days * DAY
            self.windows.append((t, self.dd_until))


class Moved(Pause):
    """The given pauses, shifted; what leaves the end of the period comes back at the start."""

    def __init__(self, windows, shift, start, end):
        super().__init__(1.0)
        self.w, self.shift, self.start, self.span = windows, shift, start, end - start

    def allows(self, seg, wallet):
        now = seg["dt_entry"].timestamp() + SEC[seg["timeframe"]]
        then = self.start + (now - self.start - self.shift) % self.span
        self.trades[seg["trade_key"]] = [wallet, 0.0]
        return not any(a <= then < b for a, b in self.w)


def load(symbol):
    raw = pd.read_csv(CANDLES / f"{symbol}_1h.csv")
    return raw[(raw.volume > 0) & (raw.low > 0)].reset_index(drop=True)


def batch(task):
    symbol, tf = task
    raw = load(symbol)
    if tf == "2h":
        how = dict(time="first", open="first", high="max", low="min", close="last", volume="sum")
        key = raw.time // 7200
        raw = raw.groupby(key).agg(how).reset_index(drop=True)
        raw["time"] = raw.time // 7200 * 7200
    trades = run_piece(raw, tf) if len(raw) > 110 else []
    costs = MarketCosts.build(symbol, raw, None, ct.get_contract_value(symbol))
    path = FUNDING / f"{symbol}_1h.csv"
    if path.exists():
        f = pd.read_csv(path).sort_values("time")
        funded = MarketCosts(f.time.to_numpy(float), f.funding_rate_pct_8h.to_numpy(float) / 800)
        costs.funding_times, costs._prefix = funded.funding_times, funded._prefix
    return dict(
        symbol=symbol,
        timeframe=tf,
        leverage=5,
        enable_partial_tp=True,
        stop_loss_pct=0.25,
        raw_trades=trades,
        market_costs=costs,
    )


def cut(b, start, end):
    keep = [
        t for t in b["raw_trades"] if start <= seconds(t["entry_time"]) + SEC[b["timeframe"]] < end
    ]
    return {**b, "raw_trades": keep}


def run(batches, wallet, gate=None, scale=1.0):
    old = RM.risk_pct_per_trade, RM.fractional_margin_cap
    RM.risk_pct_per_trade, RM.fractional_margin_cap = (x * scale for x in old)
    try:
        return SharedWalletPortfolioEngine(wallet, entry_gate=gate).run(batches)
    finally:
        RM.risk_pct_per_trade, RM.fractional_margin_cap = old


def moved_job(args):
    batches, wallet, windows, shift, start, end = args
    r = run(batches, wallet, Moved(windows, shift, start, end))
    return r["return_pct"], r["max_dd_pct"]


def smaller(batches, wallet, drop):
    """Largest scale (steps of 1%) whose worst drop is no more than ``drop``."""
    for k in range(100, 0, -1):
        r = run(batches, wallet, scale=k / 100)
        if r["max_dd_pct"] <= drop + 1e-9:
            return k, r
    return 0, None


def random_job(args):
    batches, start, end, seed = args
    rng = np.random.default_rng(seed)
    free = Pause(1000.0)
    base = run(batches, 1000.0, free)
    rows = []
    for name, rule in RULES.items():
        gate = Pause(1000.0, *rule)
        r = run(batches, 1000.0, gate)
        shifts = rng.uniform(0.05, 0.95, 20) * (end - start)
        m = np.array([moved_job((batches, 1000.0, gate.windows, s, start, end)) for s in shifts])
        res = {k: 100 * p / w for k, (w, p) in free.trades.items() if p}
        hit = [v for k, v in res.items() if k in gate.blocked]
        rows.append(
            dict(
                rule=name,
                base=base["return_pct"],
                base_dd=base["max_dd_pct"],
                ret=r["return_pct"],
                dd=r["max_dd_pct"],
                moved=m[:, 0].mean(),
                moved_dd=m[:, 1].mean(),
                blocked_n=len(hit),
                blocked_sum=sum(hit),
                kept_n=len(res) - len(hit),
                kept_sum=sum(res.values()) - sum(hit),
            )
        )
    return rows


def self_check():
    at = lambda h: datetime.fromtimestamp(ts("2026-01-05") + h * 3600)
    seg = lambda key, a, b: dict(trade_key=key, timeframe="1h", dt_entry=at(a), dt_exit=at(b))
    g = Pause(1000.0, 0.02, 0.15, 7)
    assert g.allows(seg(1, 0, 3), 1000)
    g.on_close(seg(1, 0, 3), -25, 975)  # known at 04:00
    assert g.allows(seg(2, 2, 9), 1000)  # entry at 03:00 cannot know it yet
    assert not g.allows(seg(3, 3, 9), 975) and not g.allows(seg(4, 22, 30), 975)
    assert g.allows(seg(5, 23, 30), 975)  # entry at 00:00 the next day
    g.on_close(seg(5, 23, 30), -130, 845)  # 15.5% under the peak, known at hour 31
    assert not g.allows(seg(6, 31 + 24 * 7 - 2, 300), 845)
    assert g.allows(seg(7, 31 + 24 * 7 - 1, 300), 845)
    g.on_close(seg(7, 198, 300), -10, 835)
    assert g.allows(seg(8, 400, 500), 835)  # the peak restarted, so no new pause
    m = Moved([(0, 10)], 5, 0, 100)
    s = lambda t: dict(trade_key=t, timeframe="1h", dt_entry=datetime.fromtimestamp(t - 3600))
    assert (
        m.allows(s(4), 1)
        and not m.allows(s(5), 1)
        and not m.allows(s(14), 1)
        and m.allows(s(15), 1)
    )


def money(r):
    return f"{r['return_pct']:+7.0f}%  worst drop {r['max_dd_pct']:4.1f}%"


def main():
    self_check()
    rng = np.random.default_rng(20261226)
    names = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    volume = {}
    for s in names:
        raw = load(s)
        usd = raw.volume * raw.close * ct.get_contract_value(s)
        volume[s] = usd.groupby(raw.time // DAY).sum()
    volume = pd.DataFrame(volume)
    plans = []
    for year in (2025, 2026):
        start, end = ts(f"{year}-01-01"), min(ts(f"{year + 1}-01-01"), END)
        before = volume.loc[start // DAY - 90 : start // DAY - 1]
        pool60 = before.sum()[before.iloc[:7].notna().any()].nlargest(60).index
        for _ in range(100):
            pick = rng.choice(pool60, 10, replace=False)
            plans.append(
                (year, start, end, [(s, "1h" if i < 4 else "2h") for i, s in enumerate(pick)])
            )
    tasks = sorted({t for p in plans for t in p[3]} | set(LIVE))

    with ProcessPoolExecutor(10) as pool:
        B = dict(zip(tasks, pool.map(batch, tasks, chunksize=4)))
        start = ts("2025-12-25")
        live = [cut(B[t], start, END) for t in LIVE]
        marks = {}
        for wallet in (3800.0, 1000.0):
            free = Pause(wallet)
            base = run(live, wallet, free)
            res = {k: 100 * p / w for k, (w, p) in free.trades.items() if p}
            print(
                f"\n===== LIVE TEN, ${wallet:.0f}{'' if wallet > 1000 else ' (INFORMATION)'} ====="
            )
            print(f"{'no pause':10s}{money(base)}  {len(res)} trades")
            for name, rule in RULES.items():
                gate = Pause(wallet, *rule)
                r = run(live, wallet, gate)
                shifts = rng.uniform(0.02, 0.98, 1000) * (END - start)
                jobs = [(live, wallet, gate.windows, s, start, END) for s in shifts]
                m = np.array(list(pool.map(moved_job, jobs, chunksize=25)))
                k, small = smaller(live, wallet, r["max_dd_pct"])
                ratio = r["return_pct"] / r["max_dd_pct"]
                beat = 100 * (ratio > m[:, 0] / m[:, 1]).mean()
                hit = [v for key, v in res.items() if key in gate.blocked]
                rest = [v for key, v in res.items() if key not in gate.blocked]
                print(
                    f"{name:10s}{money(r)}  {len(gate.windows)} pauses, {len(gate.blocked)} entries blocked"
                    f" | moved: median {np.median(m[:, 0]):+.0f}%, drop {np.median(m[:, 1]):.1f}%, beats {beat:.0f}%"
                    f" | smaller ({k}%): {money(small) if small else 'none'}"
                )
                print(
                    f"{'':10s}average trade without pauses, % of wallet: blocked {np.mean(hit or [0]):+.3f}"
                    f" (total {sum(hit):+.1f}), others {np.mean(rest):+.3f}"
                )
                if wallet > 1000:
                    marks[name] = [
                        r["max_dd_pct"] <= 0.8 * base["max_dd_pct"],
                        small is not None and r["return_pct"] >= small["return_pct"],
                        beat >= 95,
                    ]

        jobs = [
            ([cut(B[t], a, b) for t in coins], a, b, i) for i, (_, a, b, coins) in enumerate(plans)
        ]
        rows = []
        for (year, *_), out in zip(plans, pool.map(random_job, jobs)):
            rows += [dict(year=year, **x) for x in out]
        d = pd.DataFrame(rows)
        print("\n===== RANDOM PORTFOLIOS (averages of 100 a year) =====")
        for name in RULES:
            ok = []
            for year in (2025, 2026):
                g = d[(d.rule == name) & (d.year == year)]
                a = g.mean(numeric_only=True)
                ok.append(a.ret > a.moved and a.dd < a.moved_dd)
                n = g[["blocked_n", "blocked_sum", "kept_n", "kept_sum"]].sum()
                print(
                    f"{name:10s}{year}: no pause {a.base:+.1f}% drop {a.base_dd:.1f}% | paused {a.ret:+.1f}% drop"
                    f" {a.dd:.1f}% | moved {a.moved:+.1f}% drop {a.moved_dd:.1f}% | better than moved in"
                    f" {100 * (g.ret > g.moved).mean():.0f}% | average trade: blocked"
                    f" {n.blocked_sum / max(n.blocked_n, 1):+.3f}, others {n.kept_sum / n.kept_n:+.3f}"
                )
            marks[name].append(all(ok))
        print()
        for name, m in marks.items():
            print(
                f"MARKS {name:10s}{[bool(x) for x in m]} -> {'WORTH BUILDING' if all(m) else 'NOT PROVEN'}"
            )

        print("\n===== INFORMATION: other settings, live ten, $3,800 =====")
        grid = [(x, None, 7) for x in (0.01, 0.015, 0.03, 0.04, 0.05)]
        grid += [(None, x, n) for x in (0.10, 0.15, 0.20) for n in (3, 7, 14, 10000)]
        for rule in grid:
            gate = Pause(3800.0, *rule)
            r = run(live, 3800.0, gate)
            label = (
                f"daily {rule[0]:.1%}"
                if rule[0]
                else f"drawdown {rule[1]:.0%}, "
                + (f"{rule[2]} days" if rule[2] < 9999 else "stop for good")
            )
            print(f"{label:28s}{money(r)}  {len(gate.windows)} pauses, {len(gate.blocked)} blocked")


if __name__ == "__main__":
    main()
