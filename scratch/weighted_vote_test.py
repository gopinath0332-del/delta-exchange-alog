#!/usr/bin/env python3
"""Five-indicator vote (AlbertoCuadra "Weighted strategy" v1.4.9) on Delta coins. Plan fixed 2026-12-26 before any result.

RULES     The script's default settings, not tuned, on normal candles at 1h, 2h and 4h (the author uses BTC 4h).
VOTES     1 MACD: EMA 16 of hl2 minus EMA 36 of high, crossing its SMA 9.
          2 Stochastic RSI (14, 14, 3): 27 or less two candles ago and not 70 or more now = long;
            70 or more two candles ago and not 27 or less now = short.
          3 RSI 14: the same with 30 and 77.
          4 Supertrend flip (ATR 2, factor 2.4, against the previous candle's bands).
          5 EMA 46 / 82 cross.
          Votes 2 and 3 count only 7 or more candles after the last entry and the last exit or target fill.
ENTRY     2 or more votes on one candle; opposite votes flip the position. Both sides at once: long.
EXIT      Targets every 6.8% (long, 15% of the position each) or 13% (short, 10% each), six at most, live from
          the candle after the entry candle. Stop 6%; after target n >= 3 it moves to target n-2. The stop is
          checked at the close only, with hl2.
FILLS     Orders decided at a close fill at the next open. Targets fill at their price, or at a better open.
SIZE      $1,000 per trade, 1x, not reinvested. One position is one trade, all its parts added up.
COSTS     0.05% fee per side on everything, 0.10% slippage on all but the targets (they are limit orders),
          actual hourly funding on the part still open.
DATA      Delta only, all perpetuals from 2024 to 25 December 2026, delisted included, 200 candles warm-up.
          Earlier tests used this data: it is not unseen.

PASS MARK A timeframe passes only if ALL of these hold (halves split at 1 July 2025, by entry):
          1. average trade after costs above zero in both halves;   2. t (by entry month) at least 3.66;
          3. beats shifted signals in both halves;                  4. above zero without the best 3 coins;
          5. closed trades alone make money.
          Shifted signals: all votes of a coin moved together by a random time, 20 times, same exits and costs.

INFORMATION, cannot change the verdict: longs and shorts, holding, no costs, volume, BTC, top 15.

Run from the repo root (under a minute):  venv/bin/python scratch/weighted_vote_test.py [check]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from long_short_rsi_ema200_test import tstat
from short_rsi_ema200_test import DELTA, MIN_TRADES, MIN_VOLUME, SIDE_COST, TFS, WARMUP, load, resample
from ta.momentum import rsi

OUT = Path("reports/weighted_vote")
SPLIT = int(pd.Timestamp("2025-07-01").timestamp())
STAKE, BAR, ROLLS, GAP, FEE = 1000, 3.66, 20, 7, 0.0005
STEP, SHARE, STOP = {1: 0.068, -1: 0.13}, {1: 0.15, -1: 0.10}, 0.06


def supertrend(high, low, close, factor=2.4):
    """1 up, -1 down, as the script: ATR 2 (Wilder), flips against the previous candle's bands."""
    h, l, c = high.tolist(), low.tolist(), close.tolist()
    trend, out, atr = 1, [1], h[0] - l[0]
    up, dn = (h[0] + l[0]) / 2 - factor * atr, (h[0] + l[0]) / 2 + factor * atr
    for i in range(1, len(c)):
        tr = max(h[i] - l[i], abs(h[i] - c[i - 1]), abs(l[i] - c[i - 1]))
        atr, mid, up1, dn1 = (atr + tr) / 2, (h[i] + l[i]) / 2, up, dn
        up, dn = mid - factor * atr, mid + factor * atr
        if c[i - 1] > up1:
            up = max(up, up1)
        if c[i - 1] < dn1:
            dn = min(dn, dn1)
        trend = 1 if trend < 0 and c[i] > dn1 else -1 if trend > 0 and c[i] < up1 else trend
        out.append(trend)
    return np.array(out)


def votes(c):
    """Per candle: long and short votes of the three trend indicators, then of the two RSI ones."""
    ema = lambda s, n: s.ewm(span=n, adjust=False).mean()
    turn = lambda up, down: (up & ~up.shift(1, fill_value=True), down & ~down.shift(1, fill_value=True))
    macd = ema((c.high + c.low) / 2, 16) - ema(c.high, 36)
    line = macd.rolling(9).mean()
    st = pd.Series(supertrend(c.high, c.low, c.close), c.index)
    fast, slow = ema(c.close, 46), ema(c.close, 82)
    pairs = [turn(macd > line, macd < line), turn(st > 0, st < 0), turn(fast > slow, fast < slow)]
    r = rsi(c.close, 14)
    lowest, highest = r.rolling(14).min(), r.rolling(14).max()
    k = (100 * (r - lowest) / (highest - lowest)).rolling(3).mean()
    back = lambda s: s.shift(2, fill_value=False)
    rsis = [(back(x <= lo) & ~(x >= hi), back(x >= hi) & ~(x <= lo)) for x, lo, hi in ((k, 27, 70), (r, 30, 77))]
    add = lambda group, side: sum(p[side].to_numpy(int) for p in group)
    return add(pairs, 0), add(pairs, 1), add(rsis, 0), add(rsis, 1)


def backtest(c, v, start=WARMUP, curve=False):
    """Trades and, if asked, the running profit (fraction of one position) at every close."""
    o, h, l, cl, fund = (c[k].tolist() for k in ("open", "high", "low", "close", "funding"))
    tl, ts, rl, rs = (x.tolist() for x in v)
    n, trades, line, done, both = len(o), [], [], 0.0, 0
    side = order = 0  # order: 1 / -1 enter or flip, 2 close
    last_close = -GAP - 1  # candle of the last exit or target fill
    x = None

    def leave(i, price, part, cost):
        x["gross"] += part * side * (price / x["price"] - 1)
        x["costs"] += part * cost * price / x["price"]

    for i in range(start, n):
        if order:
            if side:
                leave(i, o[i], x["left"], SIDE_COST)
                x |= dict(exit=i, closed=True, left=0.0)
                done += x["gross"] + x["funding"] - x["costs"]
                last_close, side = i, 0
            if order != 2:
                side = order
                x = dict(side=side, entry=i, price=o[i], left=1.0, hit=0, gross=0.0, costs=SIDE_COST, funding=0.0, worst=0.0)
                trades.append(x)
            order = 0
        if side:
            p = x["price"]
            x["funding"] -= side * x["left"] * fund[i] * cl[i] / p  # longs pay positive funding
            x["worst"] = max(x["worst"], 1 - l[i] / p if side > 0 else h[i] / p - 1)
            if i == x["entry"]:
                stop = p * (1 - side * STOP)
            else:
                filled = False
                while x["hit"] < 6:
                    target = p * (1 + side * STEP[side] * (x["hit"] + 1))
                    if (h[i] if side > 0 else -l[i]) < side * target:
                        break
                    leave(i, max(o[i], target) if side > 0 else min(o[i], target), SHARE[side], FEE)
                    x["left"] -= SHARE[side]
                    x["hit"] += 1
                    filled, last_close = True, i
                if filled and x["hit"] >= 3:
                    stop = p * (1 + side * STEP[side] * (x["hit"] - 2))
                if side * ((h[i] + l[i]) / 2 - stop) <= 0:
                    order = 2
        gate = i - last_close >= GAP and (not side or i - x["entry"] >= GAP)
        long, short = tl[i] + gate * rl[i] >= 2, ts[i] + gate * rs[i] >= 2
        both += long and short
        want = 1 if long else -1 if short else 0
        if want and want != side:
            order = want
        if curve:
            line.append(done + (x["gross"] + x["left"] * side * (cl[i] / x["price"] - 1) + x["funding"] - x["costs"] if side else 0))
    if side:
        leave(n - 1, cl[-1], x["left"], SIDE_COST)
        x |= dict(exit=n - 1, closed=False)
        if curve:
            line[-1] = done + x["gross"] + x["funding"] - x["costs"]
    for x in trades:
        x["net"] = x["gross"] + x["funding"] - x["costs"]
    return trades, line, both


def job(task):
    symbol, contract_value = task
    d, trades, rolled, coins, curves = load("delta", symbol, contract_value), [], [], [], []
    if d.empty:
        return trades, rolled, coins, curves
    d.loc[d.low <= 0, "low"] = d[["open", "close"]].min(axis=1)  # two known bad candles
    recent = d[d.time > d.time.iloc[-1] - 90 * 86400]
    volume = recent.usd.sum() / max(1, (recent.time.iloc[-1] - recent.time.iloc[0]) / 86400)
    rng = np.random.default_rng(sum(map(ord, symbol)))
    for tf, hours in TFS.items():
        c = resample(d, hours)
        if len(c) <= WARMUP + 50:
            continue
        v, t = votes(c), c.time.to_numpy()
        found, line, both = backtest(c, v, curve=True)
        usual = c.usd.rolling(20, min_periods=1).mean().shift(1).to_numpy()
        for x in found:
            x |= dict(symbol=symbol, tf=tf, entry_time=t[x["entry"]], exit_time=t[x["exit"]],
                      days=(t[x["exit"]] - t[x["entry"]]) / 86400, thin=STAKE > 0.05 * usual[x["entry"]])  # fmt: skip
        trades += found
        used = [x[WARMUP:] for x in v]
        for shift in rng.integers(50, len(used[0]) - 49, ROLLS) if len(used[0]) > 100 else []:
            moved = [np.r_[np.zeros(WARMUP, int), np.roll(x, shift)] for x in used]
            rolled += [(tf, x["side"], t[x["entry"]], x["net"]) for x in backtest(c, moved)[0]]
        path = c.close.to_numpy()[WARMUP:] / c.open[WARMUP]
        move, paid = path[-1] - 1, (c.funding.to_numpy()[WARMUP:] * path).sum()
        cost, net = SIDE_COST * (1 + path[-1]), pd.Series([x["net"] for x in found], dtype=float)
        first = sum(x["net"] for x in found if x["entry_time"] < SPLIT)
        coins.append(dict(symbol=symbol, tf=tf, volume=volume, both=both, trades=sum(x["closed"] for x in found), net=net.sum(),
                          first_half=first, second_half=net.sum() - first, hold_long=move - paid - cost,
                          hold_short=-move + paid - cost, without_best2=net.sum() - net.nlargest(2).sum()))  # fmt: skip
        daily = pd.Series(line).groupby(t[WARMUP:] // 86400).last()
        curves.append(pd.DataFrame(dict(tf=tf, day=daily.index, change=np.diff(daily, prepend=0.0))))
    return trades, rolled, coins, curves


def self_check():
    def candles(rows, funding=0.0):  # rows of open, high, low, close
        c = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
        return c.assign(funding=funding, time=3600 * np.arange(len(c)), usd=1.0)

    def vote(n, **at):  # at: tl, ts, rl, rs -> {candle: votes}
        return [np.array([at.get(k, {}).get(i, 0) for i in range(n)]) for k in ("tl", "ts", "rl", "rs")]

    flat = [100, 100, 100, 100]
    # Long at 100. The entry candle's high hits nothing. Targets 1-3 fill on candle 3 (106.8, 113.6, 120.4),
    # the stop moves to 106.8, candle 4 has hl2 106 and candle 5 opens at 105.
    c = candles([flat, [100, 150, 100, 100], [100, 101, 99, 100], [100, 121, 115, 120], [110, 110, 102, 109], [105] * 4, [105] * 4])
    (x,), _, _ = backtest(c, vote(7, tl={0: 2}), 0)
    assert (x["entry"], x["exit"], x["hit"], x["closed"]) == (1, 5, 3, True)
    assert np.isclose(x["gross"], 0.15 * (0.068 + 0.136 + 0.204) + 0.55 * 0.05)
    assert np.isclose(x["costs"], 0.0015 + 0.0005 * 0.15 * (1.068 + 1.136 + 1.204) + 0.0015 * 0.55 * 1.05)
    # A low through the stop does nothing while hl2 is above it; hl2 at the stop closes at the next open.
    c = candles([flat, flat, [100, 100, 89, 99], [94, 95, 93, 94], [90] * 4, [90] * 4])
    (x,), _, _ = backtest(c, vote(6, tl={0: 2}), 0)
    assert x["exit"] == 4 and np.isclose(x["gross"], -0.10) and np.isclose(x["worst"], 0.11)
    # Short: a candle opening beyond target 1 (87) fills at the open; funding falls from the next candle; then a flip.
    c = candles([flat, flat, [80, 86, 80, 80], [80] * 4, [80] * 4, [80] * 4], [0, 0.01, 0.01, 0.01, 0.01, 0])
    short, long = backtest(c, vote(6, ts={0: 2}, tl={3: 2}), 0)[0]
    assert (short["exit"], long["entry"], long["side"], long["closed"]) == (4, 4, 1, False)
    assert np.isclose(short["gross"], 0.1 * 0.20 + 0.9 * 0.20) and np.isclose(short["funding"], 0.01 + 0.008 + 0.9 * 0.008)
    # RSI votes wait 7 candles after an entry and after a target fill; trend votes do not wait.
    rows = [flat, flat] + [[100, 107, 100, 100]] + [flat] * 12
    held = lambda **k: len(backtest(candles(rows), vote(15, tl={0: 2}, **k), 0)[0])
    assert held(rs={8: 2}) == 1 and held(rs={9: 2}) == 2 and held(ts={3: 2}) == 2 and held(ts={5: 1}, rs={5: 1}) == 1

    # Future candles never change earlier votes or trades.
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 3000)))
    before = np.r_[100, close[:-1]]
    c = candles(np.c_[before, np.maximum(before, close) * 1.004, np.minimum(before, close) * 0.996, close])
    v, cut = votes(c), 2000
    e = c.copy()
    e.loc[cut:, ["open", "high", "low", "close"]] *= rng.uniform(0.5, 2, (1000, 1))
    assert all((a[:cut] == b[:cut]).all() and a.sum() > 20 for a, b in zip(v, votes(e)))
    old, new = ([x for x in backtest(k, votes(k))[0] if x["exit"] < cut] for k in (c, e))
    assert len(old) > 20 and old == new
    trades, line, _ = backtest(c, v, curve=True)
    assert np.isclose(line[-1], sum(x["net"] for x in trades))
    print("Self-check passed")


def inr(value, decimals=0):
    """Indian digit grouping: 12,34,567."""
    whole, _, rest = f"{abs(value):.{decimals}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return ("-" if value < 0 else "") + tail + (f".{rest}" if rest else "")


def main():
    self_check()
    if "check" in sys.argv:
        return
    products = pd.read_csv(DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(job, [(s, p.contract_value) for s, p in products.iterrows()]))
    trades, coins = (pd.DataFrame([r for d in done for r in d[k]]) for k in (0, 2))
    rolled = pd.DataFrame([r for d in done for r in d[1]], columns=["tf", "side", "time", "net"])
    curves = pd.concat([c for d in done for c in d[3]])
    trades["month"] = pd.to_datetime(trades.entry_time, unit="s").dt.strftime("%Y-%m")
    trades["half"] = np.where(trades.entry_time < SPLIT, 1, 2)
    rolled["half"] = np.where(rolled.time < SPLIT, 1, 2)
    OUT.mkdir(parents=True, exist_ok=True)
    pct = lambda v: f"{v:+.2%}"
    marks, rows = [], []
    for tf in TFS:
        a, r = trades[trades.tf == tf], rolled[rolled.tf == tf]
        for name, pick in (("all", lambda x: x), ("long", lambda x: x[x.side > 0]), ("short", lambda x: x[x.side < 0]),
                           ("half 1", lambda x: x[x.half == 1]), ("half 2", lambda x: x[x.half == 2])):  # fmt: skip
            t, control = pick(a), pick(r).net.mean()
            wins, edge = t.net[t.net > 0], t.net - control
            rows.append(dict(
                tf=tf, part=name, trades=inr(len(t)), open=(~t.closed).sum(), net=pct(t.net.mean()), t=round(tstat(t.net, t.month), 2),
                median=pct(t.net.median()), no_costs=pct(t.gross.mean()), no_costs_t=round(tstat(t.gross, t.month), 2),
                funding=pct(t.funding.mean()), shifted=pct(control), edge=pct(edge.mean()), edge_t=round(tstat(edge, t.month), 2),
                win_rate=f"{(t.net > 0).mean():.0%}", avg_win=pct(wins.mean()), avg_loss=pct(t.net[t.net <= 0].mean()),
                days=round(t.days.median(), 1), total=inr(STAKE * t.net.sum()), closed_total=inr(STAKE * t.net[t.closed].sum()),
                thin=f"{t.thin.mean():.0%}", not_thin_net=pct(t.net[~t.thin.astype(bool)].mean()),
                lost_over_6=f"{(t.net < -0.0632).mean():.0%}", worst_net=pct(t.net.min()), any_target=f"{(t.hit > 0).mean():.0%}",
            ))  # fmt: skip
        halves, control = a.groupby("half").net.mean(), r.groupby("half").net.mean()
        best = a.groupby("symbol").net.sum().nlargest(3).index
        ok = [(halves > 0).all(), tstat(a.net, a.month) >= BAR, (halves > control).all(),
              a.net[~a.symbol.isin(best)].mean() > 0, a.net[a.closed].sum() > 0]  # fmt: skip
        total = curves[curves.tf == tf].groupby("day").change.sum().cumsum()
        assert np.isclose(total.iloc[-1], a.net.sum())
        marks.append(dict(tf=tf, t=round(tstat(a.net, a.month), 2)) | {f"mark{i + 1}": bool(k) for i, k in enumerate(ok)}
                     | dict(passed=all(ok), without3=pct(a.net[~a.symbol.isin(best)].mean()), best3=" ".join(best),
                            largest_fall=inr(STAKE * (total.cummax().clip(lower=0) - total).max())))  # fmt: skip
    coins["state"] = coins.symbol.map(products.state)
    trades.to_csv(OUT / "trades.csv", index=False)
    coins.sort_values("net", ascending=False).to_csv(OUT / "all_coins.csv", index=False)
    marks, rows = pd.DataFrame(marks), pd.DataFrame(rows)
    marks.to_csv(OUT / "pass_marks.csv", index=False)
    rows.to_csv(OUT / "summary.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 60)
    print("\nPASS MARKS\n", marks.to_string(index=False), "\n\nSUMMARY\n", rows.set_index(["tf", "part"]).T.to_string())
    print("\nPer coin, average ($1,000 a trade):")
    for tf, g in coins.groupby("tf"):
        print(f"  {tf}: {len(g)} coins, made money {(g.net > 0).mean():.0%}, strategy {g.net.mean():+.0%}, hold long "
              f"{g.hold_long.mean():+.0%}, hold short {g.hold_short.mean():+.0%}; both sides voted on {g.both.sum()} candles")  # fmt: skip
    show = coins.drop(columns=["both", "state"]).round(3)
    print("\nBTC\n", show[show.symbol == "BTCUSD"].to_string(index=False))
    ok = coins[(coins.state == "live") & (coins.trades >= MIN_TRADES) & (coins.volume >= MIN_VOLUME)]
    top = lambda x, by: x.sort_values(by, ascending=False).drop_duplicates("symbol").head(15)
    print("\nTOP 15\n", show.loc[top(ok, "net").index].to_string(index=False))
    top(ok, "net").to_csv(OUT / "top15.csv", index=False)
    print("\nBest 15 of the first half, then the second half:")
    for name, x in [("best timeframe", ok)] + [(tf, ok[ok.tf == tf]) for tf in TFS]:
        f = top(x[x.first_half != 0], "first_half")
        print(f"  {name}: {f.first_half.mean():+.1%} then {f.second_half.mean():+.1%}; all {x.first_half.mean():+.1%} then {x.second_half.mean():+.1%}")


if __name__ == "__main__":
    main()
