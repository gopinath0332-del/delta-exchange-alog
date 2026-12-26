#!/usr/bin/env python3
"""SMA 50/100 cross (SoftAlgoTrade "SimpleMovingAverage") on Delta coins. Plan fixed 2026-12-26 before any result.

RULES     The repo's default averages, not tuned, on normal candles at 1h, 2h and 4h.
          SMA 50 of the close crosses above SMA 100: long. Crosses below: short. An opposite cross flips the position.
STOP      5% from the entry price, not trailing, filled inside the candle at the stop, or at a worse open.
          The repo uses "50 points", which means nothing across coins; 5% is the live bot's cap (25% of margin at 5x).
          After a stop: flat until the next cross.
FILLS     A cross at a close fills at the next open. (The repo leaves a limit order at the close for 3 candles.)
VARIANTS  Information only, cannot change the verdict:
          as_coded  the repo's order size only closes on an opposite cross, so it waits for the next cross to enter
                    (a coin keeps trading one direction until a stop breaks the pattern);
          no_stop   crosses only.
REST      Size, costs, funding, data, warm-up, pass marks and shifted-signal control as in weighted_vote_test.py.

Run from the repo root (under a minute):  venv/bin/python scratch/sma_cross_test.py [check] [as_coded | no_stop]
"""

import sys
from pathlib import Path

import numpy as np
import weighted_vote_test as base

VARIANT = next((v for v in ("as_coded", "no_stop") if v in sys.argv), "main")
FLIP, STOP = VARIANT != "as_coded", None if VARIANT == "no_stop" else 0.05


def crosses(c):
    """Per candle: 1 cross up, -1 cross down, 0 none."""
    gap = (c.close.rolling(50).mean() - c.close.rolling(100).mean()).to_numpy(copy=True)
    gap[np.abs(gap) < 1e-9 * c.close.to_numpy()] = 0  # rounding noise on flat candles is not a cross
    last = np.r_[np.nan, gap[:-1]]
    return [np.where((gap >= 0) & (last < 0), 1, np.where((gap <= 0) & (last > 0), -1, 0))]


def backtest(c, v, start=base.WARMUP, curve=False, flip=FLIP, stop_loss=STOP, shorts=True):
    """Trades and, if asked, the running profit (fraction of one position) at every close."""
    o, h, l, cl, fund = (c[k].tolist() for k in ("open", "high", "low", "close", "funding"))
    cross, trades, line, done = v[0].tolist(), [], [], 0.0
    side, order, x = 0, 0, None

    def leave(i, price, closed=True):
        x.update(exit=i, closed=closed, gross=side * (price / x["price"] - 1))
        x["costs"] += base.SIDE_COST * price / x["price"]
        x["net"] = x["gross"] + x["funding"] - x["costs"]
        return x["net"]

    for i in range(start, len(o)):
        if order:
            was = side
            if side:
                done += leave(i, o[i])
                side = 0
            if (flip or not was) and (shorts or order > 0):
                side = order
                x = dict(side=side, entry=i, price=o[i], hit=0, costs=base.SIDE_COST, funding=0.0)
                trades.append(x)
            order = 0
        if side:
            x["funding"] -= side * fund[i] * cl[i] / x["price"]  # longs pay positive funding
            if stop_loss:
                stop = x["price"] * (1 - side * stop_loss)
                if side * ((l[i] if side > 0 else h[i]) - stop) <= 0:
                    done += leave(i, min(o[i], stop) if side > 0 else max(o[i], stop))
                    side = 0
        if cross[i] and cross[i] != side:
            order = cross[i]
        if curve:
            line.append(done + (side * (cl[i] / x["price"] - 1) + x["funding"] - x["costs"] if side else 0))
    if side:
        done += leave(len(o) - 1, cl[-1], closed=False)
        if curve:
            line[-1] = done
    return trades, line, 0


def self_check():
    import pandas as pd

    def candles(rows, funding=0.0):  # rows of open, high, low, close
        c = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
        return c.assign(funding=funding, time=3600 * np.arange(len(c)), usd=1.0)

    def run(rows, at, funding=0.0, flip=True, stop_loss=0.05):
        signal = np.array([at.get(i, 0) for i in range(len(rows))])
        return backtest(candles(rows, funding), [signal], 0, flip=flip, stop_loss=stop_loss)[0]

    flat = [100, 100, 100, 100]
    # Flip at the open after the cross; longs pay funding, shorts receive it; the last trade stays open.
    a, b = run([flat, flat, [104] * 4, [104] * 4, [102] * 4], {0: 1, 2: -1}, 0.01)
    assert (a["side"], a["entry"], a["exit"], a["closed"]) == (1, 1, 3, True)
    assert (b["side"], b["entry"], b["exit"], b["closed"]) == (-1, 3, 4, False)
    assert np.isclose(a["net"], 0.04 - 0.0204 - 0.0015 * 2.04)
    assert np.isclose(b["gross"], 2 / 104) and np.isclose(b["funding"], 0.01 * (1 + 102 / 104))
    # As coded: the opposite cross only closes, the next cross enters.
    rows = [flat] * 8
    assert [(x["side"], x["entry"]) for x in run(rows, {0: 1, 2: -1, 4: 1}, flip=False)] == [(1, 1), (1, 5)]
    # Stop: in the entry candle, at the stop price; a gap fills at the open; then flat until the next cross.
    (x, y) = run([flat, [100, 100, 94, 99], flat, flat, [100, 100, 100, 100]], {0: 1, 2: -1})
    assert x["exit"] == 1 and np.isclose(x["gross"], -0.05) and (y["side"], y["entry"]) == (-1, 3)
    (x,) = run([flat, flat, [110, 112, 109, 110], flat], {0: -1})
    assert x["exit"] == 2 and np.isclose(x["gross"], -0.10)
    assert run([flat, flat, [110, 112, 109, 110], flat], {0: -1}, stop_loss=None)[0]["exit"] == 3

    # Crosses match a slow count, and future candles never change earlier ones.
    rng = np.random.default_rng(1)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 3000)))
    c = candles(np.c_[close, close * 1.004, close * 0.996, close])
    (v,), up = crosses(c), [close[i - 49 : i + 1].mean() >= close[i - 99 : i + 1].mean() for i in range(99, 3000)]
    assert [(i, 1 if up[i] else -1) for i in range(1, len(up)) if up[i] != up[i - 1]] == [(i - 99, v[i]) for i in np.flatnonzero(v)]
    still = crosses(candles(np.repeat(np.r_[close[:300], np.full(300, close[299])], 4).reshape(-1, 4)))[0]
    assert np.abs(still[400:]).sum() <= 1
    e = c.copy()
    e.loc[2000:, "close"] *= 1.5
    assert (crosses(e)[0][:2000] == v[:2000]).all() and np.abs(v).sum() > 15
    trades, line, _ = backtest(c, [v], curve=True)
    assert np.isclose(line[-1], sum(x["net"] for x in trades))
    print("Self-check passed:", VARIANT)


# At import, so the worker processes get the replacements too.
base.votes, base.backtest, base.self_check = crosses, backtest, self_check
base.OUT = Path("reports/sma_cross") / VARIANT

if __name__ == "__main__":
    base.main()
