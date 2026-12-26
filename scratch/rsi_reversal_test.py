#!/usr/bin/env python3
"""RSI 30/70 reversal (Open-Trader/opentrader "rsi" bot) on Delta coins. Plan fixed 2026-12-26 before any result.

RULES     The repo's defaults, not tuned, on normal candles at 1h, 2h and 4h: RSI 14, persistence 1.
          First close with RSI below 30: buy. First close with RSI above 70: sell. Each fires once until the other
          one happens; readings between 30 and 70 change nothing.
FILLS     A signal at a close fills at the next open.
VERSIONS  as_repo    long only, no stop. This is the idea as published and gives the verdict.
          long_stop  long only, 5% stop from entry (the live bot's cap, 25% of margin at 5x).
          both       above 70 also opens a short; no stop.
          both_stop  the same with the 5% stop: what a Delta futures bot could run.
          After a stop: flat until RSI reaches the other side and the next signal.
          All four are judged by the same pass marks. A pass by another version alone is a lead, not proof.
REST      Size, costs, funding, data, warm-up, pass marks and shifted-signal control as in weighted_vote_test.py.

Run from the repo root:  venv/bin/python scratch/rsi_reversal_test.py [check] [long_stop | both | both_stop]
"""

import sys
from functools import partial
from pathlib import Path

import numpy as np
import sma_cross_test as engine
from ta.momentum import rsi

base = engine.base
VERSION = next((v for v in ("long_stop", "both_stop", "both") if v in sys.argv), "as_repo")


def signals(c):
    """Per candle: 1 on the first RSI below 30, -1 on the first above 70, 0 otherwise."""
    r = rsi(c.close, 14)
    zone = np.where(r < 30, 1, np.where(r > 70, -1, 0))
    at = np.flatnonzero(zone)
    first = at[np.r_[True, zone[at][1:] != zone[at][:-1]]] if len(at) else at
    out = np.zeros(len(c), int)
    out[first] = zone[first]
    return [out]


def self_check():
    import pandas as pd

    engine_check()
    rng = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 9000)))
    c = pd.DataFrame(dict(open=close, high=close * 1.004, low=close * 0.996, close=close, funding=0.0, usd=1.0))
    (v,) = signals(c)
    # The repo's own state machine, with a hand-written Wilder RSI.
    up = down = 0.0
    trend, slow = None, []
    for i in range(1, 9000):
        d = close[i] - close[i - 1]
        up, down = (up * 13 + max(d, 0)) / 14, (down * 13 + max(-d, 0)) / 14
        r = 100 * up / (up + down)
        now = "high" if r > 70 else "low" if r < 30 else None
        if now and now != trend:
            trend = now
            slow.append((i, -1 if now == "high" else 1))
    assert [x for x in slow if x[0] > 200] == [(i, v[i]) for i in np.flatnonzero(v) if i > 200] and len(slow) > 30
    e = c.copy()
    e.loc[2000:, "close"] *= 1.5
    assert (signals(e)[0][:2000] == v[:2000]).all()
    # Long only gives exactly the longs of the two-sided run without a stop; the running profit adds up.
    long, line, _ = engine.backtest(c, [v], curve=True, flip=True, stop_loss=None, shorts=False)
    two = engine.backtest(c, [v], flip=True, stop_loss=None)[0]
    assert long == [x for x in two if x["side"] > 0] and len(long) > 10
    assert np.isclose(line[-1], sum(x["net"] for x in long))
    print("Self-check passed:", VERSION)


# At import, so the worker processes get the replacements too.
engine_check = engine.self_check
base.votes, base.self_check = signals, self_check
base.backtest = partial(engine.backtest, flip=True, stop_loss=0.05 if "stop" in VERSION else None, shorts="both" in VERSION)
base.OUT = Path("reports/rsi_reversal") / VERSION
base.ProcessPoolExecutor = partial(base.ProcessPoolExecutor, max_workers=3)  # so the four versions can run together

if __name__ == "__main__":
    base.main()
