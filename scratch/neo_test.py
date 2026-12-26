#!/usr/bin/env python3
"""NEO, trend-switched RSI (xFFFFF/Gekko-Strategies) on Delta coins. Plan fixed 2026-12-26 before any result.

RULES     The repo's NEO.toml, not tuned, on normal candles at 1h, 2h and 4h (the repo used 10-minute candles on spot;
          Delta history here starts at 1h).
          SMA 40 below SMA 150 (bear):          RSI 15, buy below 25, sell above 50.
          Otherwise, 6-candle change <= 0 (idle): RSI 12, buy below 39, sell above 65.
          Otherwise (bull):                       RSI 10, buy below 50, sell above 80.
          Each side fires once until the other one happens.
FILLS     A signal at a close fills at the next open.
VERSIONS  as_repo    long only, no stop. This is the idea as published and gives the verdict.
          long_stop, both, both_stop: as in rsi_reversal_test.py. A pass by one of them alone is a lead, not proof.
REST      Size, costs, funding, data, 200 candles warm-up, pass marks and shifted-signal control as in
          weighted_vote_test.py. These are about variants 320 to 331 on this data.

Run from the repo root:  venv/bin/python scratch/neo_test.py [check] [long_stop | both | both_stop]
"""

from pathlib import Path

import numpy as np
import pandas as pd
import rsi_reversal_test as rsi_test
from ta.momentum import rsi

base, VERSION = rsi_test.base, rsi_test.VERSION


def signals(c):
    """Per candle: 1 on the first buy after a sell, -1 on the first sell after a buy, 0 otherwise."""
    close = c.close
    bear = close.rolling(40).mean() < close.rolling(150).mean()
    idle = ~bear & (close.diff(6) <= 0)
    pick = lambda in_bear, in_idle, in_bull: np.where(bear, in_bear, np.where(idle, in_idle, in_bull))
    r = pick(rsi(close, 15), rsi(close, 12), rsi(close, 10))
    zone = np.where(r < pick(25, 39, 50), 1, np.where(r > pick(50, 65, 80), -1, 0))
    zone[: base.WARMUP] = 0  # trading starts here, so a buy already running counts as new
    at = np.flatnonzero(zone)
    first = at[np.r_[True, zone[at][1:] != zone[at][:-1]]] if len(at) else at
    out = np.zeros(len(c), int)
    out[first] = zone[first]
    return [out]


def self_check():
    rsi_test.engine_check()
    rng = np.random.default_rng(4)
    n = 6000
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, n)))
    c = pd.DataFrame(dict(open=close, high=close * 1.004, low=close * 0.996, close=close, funding=0.0, usd=1.0))
    (v,) = signals(c)
    # The repo's own if/else, candle by candle, with a hand-written Wilder RSI.
    up, down, state, slow, seen = dict.fromkeys((10, 12, 15), 0.0), dict.fromkeys((10, 12, 15), 0.0), 0, [], set()
    for i in range(1, n):
        d, r = close[i] - close[i - 1], {}
        for k in up:
            up[k], down[k] = (up[k] * (k - 1) + max(d, 0)) / k, (down[k] * (k - 1) + max(-d, 0)) / k
            r[k] = 100 * up[k] / (up[k] + down[k])
        if i < base.WARMUP:
            continue
        if close[i - 39 : i + 1].mean() < close[i - 149 : i + 1].mean():
            name, now = "bear", -1 if r[15] > 50 else 1 if r[15] < 25 else 0
        elif close[i] / close[i - 6] - 1 <= 0:
            name, now = "idle", -1 if r[12] > 65 else 1 if r[12] < 39 else 0
        else:
            name, now = "bull", -1 if r[10] > 80 else 1 if r[10] < 50 else 0
        if now and now != state:
            state = now
            slow.append((i, now))
            seen.add((name, now))
    assert slow == [(i, v[i]) for i in np.flatnonzero(v)] and len(slow) > 50 and len(seen) >= 5, seen
    e = c.copy()
    e.loc[4000:, "close"] *= 1.5
    assert (signals(e)[0][:4000] == v[:4000]).all()
    print("Self-check passed:", VERSION)


# At import, so the worker processes get the replacements too.
base.votes, base.self_check = signals, self_check
base.OUT = Path("reports/neo") / VERSION

if __name__ == "__main__":
    base.main()
