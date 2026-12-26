#!/usr/bin/env python3
"""An 11th slot that trades the highest-volume coin with the live Donchian rules. Plan fixed 2026-12-26 before
any result; only the table of which coins get picked was looked at first.

IDEA      The user's: one extra slot, no fixed coin. Take the coin with the most volume over the last 8, 12 or 24
          hours, trade it with the unchanged Donchian rules, and look for another coin when the trade is closed.
RANKING   usd    dollar volume of the window. The literal idea, but the pick table shows BTC or ETH 98% of the time.
          surge  window volume / the coin's own hourly average of the 30 days before the window, among the 60 most
                 traded coins listed for at least 30 days. The version that really changes coins.
          change volume of the window / volume of the same number of hours just before it, same 60 coins. Added after
                 the first run, when the user said this is what they meant (12h; 8h and 24h are the neighbours).
                 Same rules, controls and marks, fixed before its result.
SLOT      While flat, the coins are ranked again at every candle close, and the slot enters only if the first one
          has a Donchian signal on that candle. After an exit it looks again from the next candle.
          The live ten and ORDERUSD (bad price) cannot be picked. 1h and 2h, no 4h.
DATA      Delta, all coins with delisted ones, 1 July 2024 to 25 December 2026. Fees, slippage, funding and the
          5% volume cap as live, for a $3,800 wallet.
MARKS     1. the average trade makes money after costs
          2. t >= 3.8, trades grouped by entry month (about 370 variants tried on this data so far)
          3. it makes money in both halves (split 1 October 2025)
          4. it still makes money without its three best coins (usd: three best trades, it has only two coins)
          5. it beats 95% of 300 slots that pick a random coin of the same 60, drawn again every window
          6. the average trade makes money at all three windows
          All six: a real edge. Everything under INFORMATION cannot change the verdict.
INFO      lock     the slot stays with its pick until that coin has traded
          usd_alt  usd without BTC and ETH
          ten+slot one year with the live ten, risk per trade x 10/11 so the total bet stays the same.
                   The ten were picked with hindsight, so this is not evidence.

Run from the repo root:  venv/bin/python scratch/volume_slot_test.py [report | 4h]
          report = only write the trades and picks of the 12h volume change to reports/volume_slot/
"""

import json
import sys
from bisect import bisect_right
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

sys.path.insert(0, "scratch")
from donchian_binance_test import BT, LEV, RM, SEC, run_piece, stats
from loss_pause_test import (
    CANDLES,
    END,
    FUNDING,
    LIVE,
    P,
    MarketCosts,
    batch,
    ct,
    cut,
    load,
    run,
    ts,
)

import numpy as np
import pandas as pd

from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy

START, SPLIT, WALLET = ts("2024-07-01"), ts("2025-10-01"), 3800.0
WINDOWS, RANKS, TFS = (8, 12, 24), ("usd", "surge", "change", "usd_alt"), ("1h", "2h")
SEC["4h"] = 14400
if "4h" in sys.argv:  # added 2026-12-26 when the user asked for it, after the 1h and 2h results
    TFS = ("4h",)
S = DonchianChannelStrategy()
# trade_from() leaves these out, so they must stay off
assert S.min_long_days == 0 and S.pnl_exit_pct is None and not S.enable_profit_milestones
assert S.enable_partial_tp and S.trail_stop_on_raw_close and S.trade_mode == "Both"
label = lambda t: datetime.fromtimestamp(int(t)).strftime("%d-%m-%y %H:%M")


def to_tf(raw, tf):
    if tf == "1h":
        return raw
    how = dict(time="first", open="first", high="max", low="min", close="last", volume="sum")
    out = raw.groupby(raw.time // SEC[tf]).agg(how).reset_index(drop=True)
    out["time"] = out.time // SEC[tf] * SEC[tf]
    return out


class Coin:
    """All candles of one coin, and the live rules started flat from any of them."""

    def __init__(self, raw):
        ha = apply_heikin_ashi(raw)
        hi, lo, c = ha.high, ha.low, ha.close
        upper = hi.rolling(S.enter_period).max().shift().to_numpy()
        lower = lo.rolling(S.exit_period).min().shift().to_numpy()
        tr = pd.concat([hi - lo, (hi - c.shift()).abs(), (lo - c.shift()).abs()], axis=1).max(
            axis=1
        )
        atr = tr.ewm(span=S.atr_period, adjust=False).mean().to_numpy()
        ema = c.ewm(span=S.ema_length, adjust=False).mean().to_numpy()
        c = c.to_numpy()
        self.sig = np.where((c >= upper) & (c > ema), 1, np.where((c <= lower) & (c < ema), -1, 0))
        self.sig[: S.ema_length + 1] = 0
        self.time = raw.time.to_numpy()
        self.at = {int(t): i for i, t in enumerate(self.time)}
        self.x = [
            a.tolist() for a in (raw.open, raw.high, raw.low, raw.close, c, upper, lower, atr)
        ]
        self.cache = {}

    def trade_from(self, i):
        """(bar of the exit, trade legs) for an entry at the close of bar i. Same order as run_backtest()."""
        if i in self.cache:
            return self.cache[i]
        o, h, l, raw_c, c, upper, lower, atr = self.x
        d, entry, a, legs = int(self.sig[i]), raw_c[i], atr[i], []
        trail, tp = entry - d * a * S.atr_mult_trail, entry + d * a * S.atr_mult_tp
        stop = entry * (1 - d * S.stop_loss_pct / LEV)
        base = dict(
            type="LONG" if d == 1 else "SHORT", entry_time=label(self.time[i]), entry_price=entry
        )
        base |= dict(entry_atr=a, t0=int(self.time[i]))
        clamp = lambda p, j: min(max(p, l[j]), h[j])
        done = None
        for j in range(i + 1, len(c)):
            level = c[j] - d * atr[j] * S.atr_mult_trail
            trail = max(trail, level) if d == 1 else min(trail, level)
            if (l[j] <= stop) if d == 1 else (h[j] >= stop):
                done = j, clamp(min(o[j], stop) if d == 1 else max(o[j], stop), j), "FIXED SL"
                break
            if d * (raw_c[j] - trail) <= 0:
                done = j, raw_c[j], "TRAIL STOP"
                break
            if not legs and ((h[j] >= tp) if d == 1 else (l[j] <= tp)):
                part = dict(
                    exit_time=label(self.time[j]), exit_price=clamp(tp, j), status="PARTIAL"
                )
                legs.append({**base, **part, "exit_pct": S.partial_pct, "t1": int(self.time[j])})
            if (c[j] <= lower[j]) if d == 1 else (c[j] >= upper[j]):
                done = j, raw_c[j], "CHANNEL EXIT"
                break
        j, price, status = done or (len(c) - 1, raw_c[-1], "CLOSED")
        last = dict(
            exit_time=label(self.time[j]), exit_price=price, status=status, t1=int(self.time[j])
        )
        legs.append({**base, **last, "partial_exit": bool(legs)})
        self.cache[i] = j, legs
        return self.cache[i]


def slot(coins, picks, tf, lock=False):
    """picks: {candle open time: symbol or None}. Returns {symbol: trade legs}."""
    out, busy, held, step = {}, 0, None, SEC[tf]
    for t in range(START, END, step):
        if t <= busy:
            continue
        name = picks.get(t)
        if lock:
            if held is None or t > coins[held].time[-1]:
                held = name
            name = held
        i = coins[name].at.get(t) if name else None
        if i is None or not coins[name].sig[i] or i == len(coins[name].time) - 1:
            continue
        j, legs = coins[name].trade_from(i)
        out.setdefault(name, []).extend(legs)
        busy, held = int(coins[name].time[j]), None
    return out


def legs_table(trades, costs, tf):
    rows = []
    for name, legs in trades.items():
        mc = costs[name]
        fee = ct.get_product_metadata(name).get("taker_commission_rate", BT.commission)
        for x in legs:
            entry, long = x["entry_price"], x["type"] == "LONG"
            size = min(
                RM.risk_pct_per_trade / (RM.atr_margin_multiplier * x["entry_atr"] / entry),
                RM.fractional_margin_cap * LEV,
            )
            room = mc.max_notional(x["entry_time"], BT.volume_participation_max) / WALLET
            part = 0.5 if x["status"] == "PARTIAL" or x.get("partial_exit") else 1.0
            t0, t1 = (datetime.fromtimestamp(x[k] + SEC[tf]) for k in ("t0", "t1"))
            rows.append(
                dict(
                    symbol=name,
                    side=x["type"],
                    t0=x["t0"] + SEC[tf],
                    month=t0.strftime("%Y-%m"),
                    part=part,
                    size=min(size, room) * part,
                    shrunk=room < size,
                    gross=(x["exit_price"] / entry - 1) * (1 if long else -1),
                    funding=mc.funding_cost(x["type"], 1.0, t0, t1),
                    cost=2 * (fee + BT.slippage_base),
                )
            )
    return pd.DataFrame(rows)


def pnl(d):
    return 100 * d["size"] * (d.gross - d.cost - d.funding)


def average(d):
    return pnl(d).sum() / d.part.sum() if len(d) else 0.0


def engine_batches(trades, costs, tf):
    one = dict(timeframe=tf, leverage=LEV, enable_partial_tp=True, stop_loss_pct=S.stop_loss_pct)
    return [
        dict(symbol=s, raw_trades=[dict(x) for x in v], market_costs=costs[s], **one)
        for s, v in trades.items()
    ]


def volumes(names):
    """Dollar volume per hour on a full clock; hours without trades are 0."""
    v = {}
    for s in names:
        raw = load(s)
        v[s] = pd.Series(
            (raw.volume * raw.close * ct.get_contract_value(s)).to_numpy(), index=raw.time
        )
    v = pd.DataFrame(v)
    first = v.apply(pd.Series.first_valid_index)
    return v.reindex(np.arange(v.index.min(), END, 3600)).fillna(0.0), first


def pools(v, first):
    """Hours x coins: among the 60 most traded of the last 30 days and listed for 30 days."""
    old = np.subtract.outer(v.index.to_numpy(), first.to_numpy()) >= 31 * 86400
    month = v.rolling(720).mean().where(old)
    return month.rank(axis=1, ascending=False) <= 60


def picks_for(v, pool, rank, window, tf):
    total = v.rolling(window).sum()
    if rank == "surge":
        before = v.rolling(720).mean().shift(window)
        score = (total / before.where(before > 0)).where(pool)
    elif rank == "change":
        before = total.shift(window)
        score = (total / before.where(before > 0)).where(pool)
    else:
        score = total.drop(columns=["BTCUSD", "ETHUSD"]) if rank == "usd_alt" else total
    # a candle opened at t is judged at its close, when its last hour is known
    t = np.arange(START, END, SEC[tf])
    score = score.loc[t + SEC[tf] - 3600]
    ok = score.notna().any(axis=1).to_numpy()
    names = score.columns.to_numpy()[np.nan_to_num(score.to_numpy(), nan=-1.0).argmax(axis=1)]
    return {int(a): (n if k else None) for a, n, k in zip(t, names, ok)}


def self_check(raws):
    """trade_from(), chained on one coin, gives exactly the trades of the live strategy's own backtest."""
    keys = ("type", "entry_time", "entry_price", "entry_atr", "exit_time", "exit_price", "status")
    n = 0
    for s in ("BTCUSD", "SOLUSD", "RIVERUSD", "PIPPINUSD", "SOXLBUSD", "AKEUSD", "FTMUSD"):
        for tf in TFS:
            raw = to_tf(raws[s], tf)
            coin, mine, i = Coin(raw), [], 0
            while i < len(raw):
                if coin.sig[i]:
                    i, legs = coin.trade_from(i)
                    mine += legs
                i += 1
            theirs = run_piece(raw, tf)
            assert len(mine) == len(theirs) > 5, (s, tf, len(mine), len(theirs))
            for a, b in zip(mine, theirs):
                for k in keys:
                    same = (
                        np.isclose(a[k], b[k], rtol=1e-9)
                        if isinstance(a[k], float)
                        else a[k] == b[k]
                    )
                    assert same, (s, tf, k, a, b)
            n += len(mine)
    # picks only know the past: changing later volume must not change earlier picks
    v, first = volumes(["BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "DOGEUSD"])
    w = v.copy()
    w.loc[SPLIT:] = w.loc[SPLIT:].to_numpy()[:, ::-1] * 7
    for rank in RANKS:
        for tf in TFS:
            a, b = (picks_for(x, pools(x, first), rank, 12, tf) for x in (v, w))
            assert all(a[t] == b[t] for t in a if t < SPLIT) and a != b
    print(f"Self-check passed: {n} trade legs equal to the live strategy's backtest")


def batch_costs(symbol, raw):
    costs = MarketCosts.build(symbol, raw, None, ct.get_contract_value(symbol))
    path = FUNDING / f"{symbol}_1h.csv"
    if path.exists():
        f = pd.read_csv(path).sort_values("time")
        funded = MarketCosts(f.time.to_numpy(float), f.funding_rate_pct_8h.to_numpy(float) / 800)
        costs.funding_times, costs._prefix = funded.funding_times, funded._prefix
    return costs


def study(tf):
    names = [s for s in P.symbol if (CANDLES / f"{s}_1h.csv").exists() and s != "ORDERUSD"]
    live = {s for s, _ in LIVE}
    raws = {s: to_tf(load(s), tf) for s in names if s not in live}
    raws = {s: r for s, r in raws.items() if len(r) > 110}
    coins = {s: Coin(r) for s, r in raws.items()}
    costs = {}
    v, first = volumes(list(coins))
    pool = pools(v, first)
    rng = np.random.default_rng(20261226)

    def table(trades):
        for s in trades:
            if s not in costs:
                costs[s] = batch_costs(s, raws[s])
        return legs_table(trades, costs, tf)

    clock = np.arange(START, END, SEC[tf])
    members = pool.loc[clock + SEC[tf] - 3600].to_numpy()
    cols, rand = pool.columns.to_numpy(), {}
    for w in WINDOWS:
        every = w * 3600 // SEC[tf]
        rand[w] = []
        for _ in range(300):
            draw = np.repeat([rng.choice(cols[m]) for m in members[::every]], every)[: len(clock)]
            rand[w].append(average(table(slot(coins, dict(zip(clock.tolist(), draw)), tf))))
        rand[w] = np.array(rand[w])

    start = ts("2025-12-25")
    ten = [cut(batch(t), start, END) for t in LIVE]
    alone = run(ten, WALLET)
    rows = []
    for rank in RANKS:
        for lock in (False, True):
            for w in WINDOWS:
                trades = slot(coins, picks_for(v, pool, rank, w, tf), tf, lock)
                d = table(trades)
                d["pnl"] = pnl(d)
                mean, t, n = stats(d, d.cost)
                by_coin = d.groupby("symbol").pnl.sum()
                by_trade = d.groupby(["symbol", "t0"]).pnl.sum()
                if rank in ("surge", "change"):
                    rest = d[~d.symbol.isin(by_coin.nlargest(3).index)].pnl.sum()
                else:
                    rest = by_trade.sum() - by_trade.nlargest(3).sum()
                solo = run(engine_batches(trades, costs, tf), WALLET)
                extra = [cut(b, start, END) for b in engine_batches(trades, costs, tf)]
                both = run(ten + [b for b in extra if b["raw_trades"]], WALLET, scale=10 / 11)
                size = d["size"].sum()
                rows.append(
                    dict(
                        tf=tf, rank=rank, lock=lock, window=w, trades=n, coins=d.symbol.nunique(), mean=mean, t=t,
                        gross=100 * (d["size"] * d.gross).sum() / size,
                        net=d.pnl.sum() / size,
                        h1=average(d[d.t0 < SPLIT]), h2=average(d[d.t0 >= SPLIT]), rest=rest,
                        long=average(d[d.side == "LONG"]), short=average(d[d.side == "SHORT"]),
                        long_n=d[d.side == "LONG"].part.sum(), beats=100 * (mean > rand[w]).mean(),
                        shrunk=100 * d.shrunk.mean(), wallet=solo["return_pct"], drop=solo["max_dd_pct"],
                        both=both["return_pct"], both_drop=both["max_dd_pct"],
                        best=" ".join(f"{s[:-3]}{x:+.0f}" for s, x in by_coin.nlargest(3).items()),
                    )
                )  # fmt: skip
    return rows, {w: np.percentile(r, [5, 50, 95]) for w, r in rand.items()}, alone


def report(tf, window=12):
    """CSV files for comparing with a chart: every trade of the volume-change slot, and every change of its pick."""
    live = {s for s, _ in LIVE} | {"ORDERUSD"}
    raws = {s: load(s) for s in P.symbol if s not in live and (CANDLES / f"{s}_1h.csv").exists()}
    raws = {s: r for s, r in ((s, to_tf(r, tf)) for s, r in raws.items()) if len(r) > 110}
    coins = {s: Coin(r) for s, r in raws.items()}
    v, first = volumes(list(coins))
    picks = picks_for(v, pools(v, first), "change", window, tf)
    total = v.rolling(window).sum()
    when = lambda t, zone: pd.Timestamp(int(t), unit="s", tz="UTC").tz_convert(zone)
    show = lambda t, zone: when(t, zone).strftime("%Y-%m-%d %H:%M")
    ist = "Asia/Kolkata"

    def volume(s, t):
        hour = t + SEC[tf] - 3600
        now, before = total.at[hour, s], total.at[hour - window * 3600, s]
        return {
            f"volume_last_{window}h_usd": round(now),
            f"volume_{window}h_before_usd": round(before),
            "volume_change_pct": round(100 * (now / before - 1), 1),
        }

    rows = []
    for s, legs in slot(coins, picks, tf).items():
        d = legs_table({s: legs}, {s: batch_costs(s, raws[s])}, tf)
        d["pnl"], d["raw"] = pnl(d), 100 * d.part * (d.gross - d.cost - d.funding)
        d = d.groupby("t0")[["pnl", "raw", "size"]].sum()
        parts = {x["t0"]: x for x in legs if x["status"] == "PARTIAL"}
        for x in legs:
            if x["status"] == "PARTIAL":
                continue
            half, r = parts.get(x["t0"]), d.loc[x["t0"] + SEC[tf]]
            rows.append(
                {
                    "coin": s,
                    "side": x["type"],
                    "entry_candle_ist": show(x["t0"], ist),
                    "entry_candle_utc": show(x["t0"], "UTC"),
                    "entry_price": x["entry_price"],
                    "half_exit_candle_ist": show(half["t1"], ist) if half else "",
                    "half_exit_price": half["exit_price"] if half else "",
                    "exit_candle_ist": show(x["t1"], ist),
                    "exit_candle_utc": show(x["t1"], "UTC"),
                    "exit_price": x["exit_price"],
                    "exit_reason": x["status"],
                    "price_result_after_costs_pct": round(r.raw, 2),
                    "wallet_result_pct": round(r.pnl, 3),
                    "invested_margin_usd": round(r["size"] * WALLET / LEV, 2),
                    "position_usd": round(r["size"] * WALLET, 2),
                    "pnl_usd": round(r.pnl / 100 * WALLET, 2),
                    **volume(s, x["t0"]),
                }
            )
    out = Path("reports/volume_slot")
    out.mkdir(parents=True, exist_ok=True)
    trades = pd.DataFrame(rows).sort_values("entry_candle_utc", ascending=False)
    trades.to_csv(out / f"trades_{window}h_volume_change_{tf}.csv", index=False)
    busy = [(a, b) for a, b in zip(trades.entry_candle_utc, trades.exit_candle_utc)][::-1]
    starts, old, changes = [a for a, _ in busy], None, []
    for t, s in picks.items():
        if s and s != old:
            k = bisect_right(starts, show(t, "UTC")) - 1
            in_trade = k >= 0 and busy[k][0] < show(t, "UTC") <= busy[k][1]
            when_ = {"candle_ist": show(t, ist), "candle_utc": show(t, "UTC")}
            changes.append(
                {**when_, "top_coin": s, **volume(s, t), "slot_already_in_trade": in_trade}
            )
        old = s
    pd.DataFrame(changes[::-1]).to_csv(out / f"picks_{window}h_volume_change_{tf}.csv", index=False)
    print(tf, len(trades), "trades,", len(changes), "changes of the top coin ->", out)


def html(window=12):
    """One page from the CSV files of report()."""
    out, data = Path("reports/volume_slot"), {}
    names = {
        "entry_candle_utc": "entry",
        "half_exit_candle_ist": "half",
        "half_exit_price": "half_price",
        "exit_candle_utc": "exit",
        "exit_reason": "reason",
        "price_result_after_costs_pct": "result",
        "wallet_result_pct": "wallet",
        "invested_margin_usd": "margin",
        "position_usd": "position",
        "pnl_usd": "pnl",
        "candle_utc": "time",
        "top_coin": "coin",
        "slot_already_in_trade": "busy",
        f"volume_last_{window}h_usd": "now",
        f"volume_{window}h_before_usd": "before",
        "volume_change_pct": "change",
    }
    for kind, title in (("trades", "Trades"), ("picks", "Top coin changes")):
        for tf in ("2h", "1h"):
            d = pd.read_csv(out / f"{kind}_{window}h_volume_change_{tf}.csv").rename(columns=names)
            d = d.drop(
                columns=["entry_candle_ist", "exit_candle_ist", "candle_ist"], errors="ignore"
            )
            for c in {"entry", "half", "exit", "time"} & set(d.columns):
                zone = "Asia/Kolkata" if c == "half" else "UTC"
                t = pd.to_datetime(d[c]).dt.tz_localize(zone)
                d[c] = (t - pd.Timestamp(0, tz="UTC")) // pd.Timedelta("1s")
            data[f"{title} {tf}"] = {"kind": kind, "rows": json.loads(d.to_json(orient="records"))}
    page = Path("scratch/volume_slot_report.tmpl").read_text()
    page = page.replace("/*DATA*/null", json.dumps(data, separators=(",", ":")))
    (out / f"volume_change_{window}h_report.html").write_text(page)


def main():
    if sys.argv[1:] == ["report"]:
        for tf in TFS:
            report(tf)
        return html()
    self_check(
        {s: load(s) for s in ("BTCUSD SOLUSD RIVERUSD PIPPINUSD SOXLBUSD AKEUSD FTMUSD").split()}
    )
    with ProcessPoolExecutor(2) as pool:
        done = list(pool.map(study, TFS))
    d = pd.DataFrame([r for rows, _, _ in done for r in rows])
    for (rank, lock), g in d.groupby(["rank", "lock"], sort=False):
        info = lock or rank == "usd_alt"
        print(f"\n===== {rank}{', lock' if lock else ''}{' (INFORMATION)' if info else ''} =====")
        for tf, h in g.groupby("tf"):
            for r in h.itertuples():
                print(
                    f"{tf} {r.window:2d}h {r.trades:5.0f} trades {r.coins:3d} coins | {r.mean:+.3f}% of wallet a trade,"
                    f" t {r.t:+.2f}, halves {r.h1:+.3f} {r.h2:+.3f}, long {r.long:+.3f} ({r.long_n:.0f}) short"
                    f" {r.short:+.3f} | of position {r.gross:+.2f}% before, {r.net:+.2f}% after costs | without best 3"
                    f" {r.rest:+.0f}% | beats {r.beats:.0f}% of random | shrunk {r.shrunk:.0f}% | alone {r.wallet:+.0f}%,"
                    f" drop {r.drop:.0f}% | ten+slot {r.both:+.0f}%, drop {r.both_drop:.1f}% | {r.best}"
                )
                m = [
                    r.mean > 0,
                    r.t >= 3.8,
                    r.h1 > 0 and r.h2 > 0,
                    r.rest > 0,
                    r.beats >= 95,
                    (h["mean"] > 0).all(),
                ]
                if not info:
                    print(
                        f"       MARKS {[int(x) for x in m]} -> {'REAL EDGE' if all(m) else 'NOT PROVEN'}"
                    )
    for tf, (_, r, alone) in zip(TFS, done):
        print(
            f"\nrandom slots {tf}, average trade % of wallet (5th, median, 95th):",
            {w: x.round(3).tolist() for w, x in r.items()},
        )
    print(
        f"live ten alone, one year: {alone['return_pct']:+.0f}%, worst drop {alone['max_dd_pct']:.1f}%"
    )


if __name__ == "__main__":
    main()
