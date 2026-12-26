#!/usr/bin/env python3
"""RSRS and VCP (whchien/ai-trader) on Delta coins. Plan fixed 2026-12-26 before any result.

RULES     The repo's defaults, not tuned, long only, on normal candles at 1h, 2h, 4h and 1d (the author uses daily stocks).
  rsrs    Slope of a straight line through the last 20 highs (up) against lows (across).
          Buy when flat and the slope is above 0.8. Sell when it is below 0.5.
          20 equal lows count as slope 0, a sell: the repo's fit fails there and falls back to 0.
  vcp     Buy when flat and all hold: close is the highest of 100 candles; in one of the last 5 candles both the
          average volume and the price deviation of 10 candles were below 0.7 of those of 60; volume above 0.8 of its
          20-candle average; close above SMA 250; lowest close of 20 above 0.7 of the highest.
          Sell when the close is below SMA 60. The repo's "volume x price above 2,000,000" a day is read as
          $2,000,000 traded in the last 24 hours.
STOP      As published: none. With "stop": 5% from entry (the live bot's cap, 25% of margin at 5x), then flat until
          the sell condition has been seen and a new buy comes.
FILLS     A signal at a close fills at the next open.
VERDICT   Each idea is judged as published. A pass by the stop version or one timeframe alone is a lead, not proof.
REST      Size, costs, funding, data, 200 candles warm-up, pass marks and shifted-signal control as in
          weighted_vote_test.py. These are about variants 304 to 319 on this data.

Run from the repo root:  venv/bin/python scratch/rsrs_vcp_test.py [check] rsrs|vcp [stop]
"""

import sys
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import sma_cross_test as engine

base = engine.base
IDEA, STOP = "vcp" if "vcp" in sys.argv else "rsrs", 0.05 if "stop" in sys.argv else None


def windows(s, n):
    """The last n values at every candle, empty (nan) for the first n - 1."""
    x = np.r_[np.full(n - 1, np.nan), np.asarray(s, float)]
    return np.lib.stride_tricks.sliding_window_view(x, n)


def rsrs(c, n=20):
    x, y = windows(c.low, n), windows(c.high, n)
    dx = x - x.mean(axis=1, keepdims=True)
    flat = x.max(axis=1) == x.min(axis=1)
    slope = np.where(flat, 0, (dx * y).sum(axis=1) / np.where(flat, 1, (dx * dx).sum(axis=1)))
    return slope > 0.8, slope < 0.5


def vcp(c):
    close, volume = c.close.to_numpy(), c.volume.to_numpy()
    mean = lambda x, n: windows(x, n).mean(axis=1)
    spread = lambda n: windows(close, n).std(axis=1)
    quiet = (mean(volume, 10) < 0.7 * mean(volume, 60)) & (spread(10) < 0.7 * spread(60))
    day = windows(c.usd, max(1, round(86400 / c.time.diff().median()))).sum(axis=1)
    recent = windows(close, 20)
    buy = (
        (windows(quiet, 5).max(axis=1) > 0) & (close == windows(close, 100).max(axis=1)) & (volume > 0.8 * mean(volume, 20))
        & (day > 2_000_000) & (close > mean(close, 250)) & (recent.min(axis=1) > 0.7 * recent.max(axis=1))
    )  # fmt: skip
    return buy, close < mean(close, 60) * (1 - 1e-9)  # rounding on flat candles is not a sell


def resample(d, hours):
    """Adds the real volume; the shared helper keeps only the dollars."""
    c = plain_resample(d, hours)
    return c.assign(volume=c.time.map(d.groupby(d.time // (3600 * hours) * 3600 * hours).volume.sum()))


def signals(c):
    """Per candle: 1 on the first buy after a sell condition, -1 on the first sell condition after a buy."""
    buy, sell = {"rsrs": rsrs, "vcp": vcp}[IDEA](c)
    zone = np.where(buy, 1, np.where(sell, -1, 0))
    zone[: base.WARMUP] = 0  # trading starts here, so a buy already running counts as new
    at = np.flatnonzero(zone)
    first = at[np.r_[True, zone[at][1:] != zone[at][:-1]]] if len(at) else at
    out = np.zeros(len(c), int)
    out[first] = zone[first]
    return [out]


def self_check():
    engine_check()
    rng = np.random.default_rng(5)
    n = 20000
    close = 100 * np.exp(np.cumsum(rng.normal(0.0002, 0.01, n) * (1 + np.sin(np.arange(n) / 27))))
    hi, lo = close * (1 + rng.uniform(0, 0.01, n)), close * (1 - rng.uniform(0, 0.01, n))
    c = pd.DataFrame(dict(open=close, high=hi, low=lo, close=close, funding=0.0, time=3600 * np.arange(n)))
    c["volume"] = 85_000 / close * np.exp(rng.normal(0, 0.2, n) + np.sin(np.arange(n) / 27) + 0.3 * np.sin(np.arange(n) / 900))
    c["usd"] = c.volume * close
    c.loc[500:540, "low"] = lo[500:541] = close[500:541].min() * 0.98
    buy, sell = rsrs(c)
    assert sell[519:541].all() and not (buy | sell)[:19].any()
    for i in rng.integers(600, n, 200):
        slope = np.polyfit(lo[i - 19 : i + 1], hi[i - 19 : i + 1], 1)[0]
        assert buy[i] == (slope > 0.8) and sell[i] == (slope < 0.5)
    buy, sell = vcp(c)
    v, rich = c.volume.to_numpy(), windows(c.usd, 24).sum(axis=1) > 2e6
    for i in np.r_[np.flatnonzero(buy)[:40], rng.integers(260, n, 300)]:
        a = lambda x, k, j=i: x[j - k + 1 : j + 1]
        quiet = any(a(v, 10, j).mean() < 0.7 * a(v, 60, j).mean() and a(close, 10, j).std() < 0.7 * a(close, 60, j).std()
                    for j in range(i - 4, i + 1))  # fmt: skip
        want = (quiet and close[i] == a(close, 100).max() and v[i] > 0.8 * a(v, 20).mean() and a(c.usd.to_numpy(), 24).sum() > 2e6
                and close[i] > a(close, 250).mean() and a(close, 20).min() > 0.7 * a(close, 20).max())  # fmt: skip
        assert buy[i] == want and sell[i] == (close[i] < a(close, 60).mean())
    assert buy.sum() > 20 and 0.2 < rich.mean() < 0.8, (buy.sum(), rich.mean())
    still = c[:700].assign(close=0.1, volume=1.0)
    assert not vcp(still)[1].any()
    assert np.allclose(resample(c.assign(time=c.time + 3600), 24).volume[1:5], [v[23 + 24 * k : 47 + 24 * k].sum() for k in range(4)])
    e = c.copy()
    e.loc[4000:, ["high", "low", "close", "volume"]] *= 1.5
    s = signals(c)[0]
    assert (signals(e)[0][:4000] == s[:4000]).all() and np.abs(s).sum() > 10
    print("Self-check passed:", IDEA, STOP)


# At import, so the worker processes get the replacements too.
engine_check, plain_resample = engine.self_check, base.resample
base.resample = resample
base.TFS = base.TFS | {"1d": 24}
base.votes, base.self_check = signals, self_check
base.backtest = partial(engine.backtest, flip=True, stop_loss=STOP, shorts=False)
base.OUT = Path("reports/rsrs_vcp") / (IDEA + ("_stop" if STOP else ""))
base.ProcessPoolExecutor = partial(base.ProcessPoolExecutor, max_workers=3)  # so the four runs can go together

if __name__ == "__main__":
    base.main()
