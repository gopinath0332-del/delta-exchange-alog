#!/usr/bin/env python3
"""EMA + Supertrend (pine/crude-oil-mini-EMA-Supertrend.pine) on all Delta coins. Plan fixed 2026-12-29 before any result.

RULES     As in the Pine file, long and short, no stop loss. Signals at a close fill at the next open.
          Entry, on two closes in a row: close beyond EMA 200, Supertrend and EMA 20/50 on the same side, EMA 200 not flat.
          Exit on one close: close beyond EMA 200 and Supertrend both against the trade.
          Half closes at a limit N ATRs from the entry; it can fill in the entry candle. The ATR is the signal candle's.
          After a full exit no new entry signal for the rest of that UTC day (not on 1d, as in the Pine file).
SETTINGS  default  Supertrend 10 / 3, target 2 ATR.
          mine     Supertrend 10 / 13, target 5.5 ATR: the user's crude oil settings. Not tuned on crypto.
FRAMES    1h, 2h, 4h, 1d: every crypto perpetual, delisted included, from March 2024. The user prefers 1h and 2h.
          Tokenised stocks, funds, gold, silver and oil are left out (added after the first run: the user asked for crypto only).
          5m, 15m, 30m: only BTC, ETH, SOL, XRP, DOGE, as no other coin has shorter candles. Information only.
CANDLES   Normal. "ha" (asked for on 2026-12-29 after seeing the normal results; variants 485 to 488): EMAs, Supertrend, ATR,
          flat check and closes use Heikin Ashi candles. Fills, target hits, funding and costs stay on real prices. The Pine
          file itself refuses Heikin Ashi charts, because TradingView would fill at prices that were never traded.
REST      $1,000 a trade, 1x, not reinvested; 0.05% fee a side, 0.10% slippage except on the target (limit order); real
          funding; warm-up 200 candles; pass marks and shifted-signal control as in weighted_vote_test.py, t bar 3.8.
          About 470 variants used this data before; these are 471 to 478, plus 6 on short timeframes.
COINS     Every live coin with 5+ closed trades and $25,000 daily volume: share of 200 shifted copies that made less.
          Picking: best 5 coins so far, traded the next quarter only (ema_cross_coins.pick). No hindsight.

Run from the repo root:  venv/bin/python scratch/ema_supertrend_test.py [mine] [ha] [check]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
import structlog
import ema_cross_coins as picker

sys.path.insert(0, ".")
from backtest.candle_transform import apply_heikin_ashi  # noqa: E402

structlog.configure(wrapper_class=structlog.make_filtering_bound_logger(20))  # the helper logs every call

base, cross = picker.base, picker.e
MINE, HA = "mine" in sys.argv, "ha" in sys.argv
FACTOR, TARGET = (13.0, 5.5) if MINE else (3.0, 2.0)
SHORT_COINS, SHORT_TFS = ["BTCUSD", "ETHUSD", "SOLUSD", "XRPUSD", "DOGEUSD"], {"5m": 1 / 12, "15m": 0.25, "30m": 0.5}
FEE = 0.0005
PRODUCTS = pd.read_csv(base.DELTA / "delta_crypto_data_1H_from_2024/_products.csv")
NOT_CRYPTO = set(PRODUCTS.symbol[PRODUCTS.description.str.contains("bStocks Token|xStock Token|ONDO Token|Gold Token|1 oz of silver", na=False)])


def load(source, symbol, value):
    """Empty for what is not crypto; base.job skips those."""
    d = cross_load(source, symbol, value)
    return d.iloc[:0] if symbol in NOT_CRYPTO else d


def smooth(values, alpha, n):
    """Pine's ta.ema / ta.rma: empty for n-1 candles, then the plain average, then smoothed."""
    out = np.full(len(values), np.nan)
    if len(values) >= n:
        seeded = np.r_[np.mean(values[:n]), values[n:]]
        out[n - 1 :] = pd.Series(seeded).ewm(alpha=alpha, adjust=False).mean()
    return out


def indicators(c):
    h, l, cl = (c[k].to_numpy(float) for k in ("high", "low", "close"))
    last = np.r_[np.nan, cl[:-1]]
    tr = np.fmax(h - l, np.fmax(abs(h - last), abs(l - last)))
    atr = lambda n: smooth(tr, 1 / n, n)
    ema = lambda n: smooth(cl, 2 / (n + 1), n)
    return ema(200), ema(20), ema(50), atr(10), atr(20)


def supertrend(c, atr):
    """1 bullish, -1 bearish, 0 not ready. As ta.supertrend."""
    mid, cl, out = ((c.high + c.low) / 2).tolist(), c.close.tolist(), [0] * len(c)
    a, side, up, dn = atr.tolist(), 0, None, None
    for i in range(len(cl)):
        if a[i] != a[i]:
            continue
        lower, upper = mid[i] - FACTOR * a[i], mid[i] + FACTOR * a[i]
        if side:
            lower = lower if lower > dn or cl[i - 1] < dn else dn
            upper = upper if upper < up or cl[i - 1] > up else up
            side = (1 if cl[i] > upper else -1) if side < 0 else (-1 if cl[i] < lower else 1)
        else:
            side = -1  # Pine starts in a downtrend
        up, dn, out[i] = upper, lower, side
    return np.array(out)


def signals(c):
    if not HA:
        return plain_signals(c)
    h = apply_heikin_ashi(c)
    enter, leave, reach = plain_signals(h)
    return [enter, leave, reach * (h.close / c.close).to_numpy()]  # target distance as a part of the real close


def plain_signals(c):
    """Per candle: entry side, exit side (1 closes longs, -1 closes shorts), target distance as a part of the close."""
    trend, fast, slow, atr10, atr20 = indicators(c)
    cl, st = c.close.to_numpy(float), supertrend(c, atr10)
    with np.errstate(invalid="ignore"):
        slope = np.abs(trend - np.r_[np.full(20, np.nan), trend[:-20]]) >= 0.5 * atr20
        side = np.where(cl > trend, 1, np.where(cl < trend, -1, 0))
    setup = np.where(slope & (side == st) & (np.sign(np.nan_to_num(fast - slow)) == side), side, 0)
    setup[: base.WARMUP] = 0
    return [np.where(setup == np.r_[0, setup[:-1]], setup, 0), np.where(side == st, -side, 0), np.nan_to_num(TARGET * atr10 / cl)]


def backtest(c, v, start=200, curve=False):
    o, h, l, cl, fund = (c[k].tolist() for k in ("open", "high", "low", "close", "funding"))
    enter, leave_at, reach = (x.tolist() for x in v)
    daily = len(c) > 1 and np.median(np.diff(c.time)) >= 86400
    day = (c.time // 86400).tolist()
    trades, line, done, side, order, x, closed_day = [], [], 0.0, 0, 0, None, None

    def part(price, size, cost):
        x["gross"] += size * side * (price / x["price"] - 1)
        x["costs"] += size * cost * price / x["price"]

    def finish(i, price, closed):
        part(price, x["left"], base.SIDE_COST)
        x.update(exit=i, closed=closed, net=x["gross"] + x["funding"] - x["costs"])
        return x["net"]

    for i in range(start, len(o)):
        if order == 2:
            done += finish(i, o[i], True)
            side, closed_day = 0, day[i]
        elif order:
            side = order
            x = dict(side=side, entry=i, price=o[i], left=1.0, hit=0, gross=0.0, costs=base.SIDE_COST, funding=0.0, worst=0.0)
            target = o[i] + side * reach[i - 1] * cl[i - 1]
            trades.append(x)
        order = 0
        if side:
            p = x["price"]
            x["funding"] -= side * x["left"] * fund[i] * cl[i] / p  # longs pay positive funding
            x["worst"] = max(x["worst"], 1 - l[i] / p if side > 0 else h[i] / p - 1)
            if not x["hit"] and side * ((h[i] if side > 0 else l[i]) - target) >= 0:
                part(max(o[i], target) if side > 0 else min(o[i], target), 0.5, FEE)
                x["left"], x["hit"] = 0.5, 1
            if leave_at[i] == side:
                order = 2
        elif enter[i] and (daily or day[i] != closed_day):
            order = enter[i]
        if curve:
            line.append(done + (x["gross"] + x["left"] * side * (cl[i] / x["price"] - 1) + x["funding"] - x["costs"] if side else 0))
    if side:
        done += finish(len(o) - 1, cl[-1], False)
        if curve:
            line[-1] = done
    return trades, line, 0


def stats(symbol, tf, c, rolls=200):
    """One coin on one timeframe, and how many shifted copies made less."""
    v, t, w = signals(c), c.time.to_numpy(), base.WARMUP
    found, line, _ = backtest(c, v, curve=True)
    x = pd.DataFrame(found)
    used, rng = [a[w:] for a in v], np.random.default_rng(7)
    if len(x) < 2 or len(used[0]) < 100:
        return None
    run = lambda k: sum(y["net"] for y in backtest(c, [np.r_[np.zeros(w), np.roll(a, k)].astype(a.dtype) for a in used])[0])
    luck = np.mean([run(k) < x.net.sum() for k in rng.integers(20, len(used[0]) - 19, rolls)])
    line, net, first = np.array(line), x.net, t[x.entry] < base.SPLIT
    usual = c.usd.rolling(20, min_periods=1).mean().shift(1).to_numpy()
    return dict(symbol=symbol, tf=tf, since=pd.Timestamp(t[w], unit="s").date(), trades=len(x), win=(net > 0).mean(), avg=net.mean(), net=net.sum(),
                no_best2=net.sum() - net.nlargest(2).sum(), first_half=net[first].sum(), second_half=net[~first].sum(),
                long=net[x.side > 0].sum(), short=net[x.side < 0].sum(), fall=(np.maximum.accumulate(np.maximum(line, 0)) - line).max(),
                worst=net.min(), adverse=x.worst.max(), beats=luck, t=base.tstat(net, pd.Series(pd.to_datetime(t[x.entry], unit="s").strftime("%Y-%m"))) if len(x) > 4 else np.nan,
                before_costs=x.gross.sum(), open=net[~x.closed].sum(), thin=np.mean(1000 > 0.05 * usual[x.entry]))  # fmt: skip


def coin_job(task):
    symbol, value, tfs = task
    d = base.load("delta", symbol, value)
    d.loc[d.low <= 0, "low"] = d[["open", "close"]].min(axis=1)  # two known bad candles, as in base.job
    return [r for tf in tfs if (r := stats(symbol, tf, base.resample(d, base.TFS[tf])))]


def short_job(task):
    symbol, value = task
    d = pd.read_csv(base.DELTA / f"delta_crypto_data_5M_from_2024/{symbol}_5m.csv").sort_values("time")
    hourly = base.load("delta", symbol, value).set_index("time").funding
    d = d[d.time >= pd.Timestamp("2024-07-01").timestamp()].reset_index(drop=True)  # hardly any trading before
    d["usd"], d["funding"] = d.volume * d.close * value, (d.time // 3600 * 3600).map(hourly).fillna(0) / 12
    return [stats(symbol, tf, base.resample(d, hours), 100) for tf, hours in SHORT_TFS.items()]


def coins():
    products = pd.read_csv(base.DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
    a, k = pd.read_csv(base.OUT / "trades.csv"), pd.read_csv(base.OUT / "all_coins.csv")
    k = k[(k.state == "live") & (k.trades >= base.MIN_TRADES) & (k.volume >= base.MIN_VOLUME)]
    with ProcessPoolExecutor() as pool:
        rows = [r for rs in pool.map(coin_job, [(s, products.contract_value[s], list(g.tf)) for s, g in k.groupby("symbol")]) for r in rs]
        short = [r for rs in pool.map(short_job, [(s, products.contract_value[s]) for s in SHORT_COINS]) for r in rs]
    r = pd.DataFrame(rows).merge(k[["symbol", "tf", "volume", "hold_long"]], on=["symbol", "tf"]).sort_values("net", ascending=False)
    check = a[a.symbol.isin(r.symbol)].groupby(["symbol", "tf"]).net.sum()
    assert all(np.isclose(check[s, tf], n) for s, tf, n in zip(r.symbol, r.tf, r.net))
    r.to_csv(base.OUT / "coins_checked.csv", index=False)
    print("\nTOP 10, best timeframe of each coin (1 = $1,000)\n", r.drop_duplicates("symbol").head(10).round(3).to_string(index=False))
    print("\nTOP 10 on each timeframe\n", r.groupby("tf").head(10).sort_values(["tf", "net"], ascending=[True, False]).round(3).to_string(index=False))
    print("\nCoins that beat 95% of shifted copies (5% expected by luck)\n", r.groupby("tf").beats.agg(coins="size", share=lambda x: (x >= 0.95).mean()).round(3))
    print("\nShort timeframes\n", pd.DataFrame(short).sort_values(["tf", "symbol"]).round(3).to_string(index=False))
    pd.DataFrame(short).to_csv(base.OUT / "short_timeframes.csv", index=False)
    print("\nPICKING THE BEST 5 EVERY QUARTER")
    for tf in base.TFS:
        q = picker.pick(a[a.tf == tf])
        print(f"  {tf}: {q.trades.sum()} trades, {q.net.sum():+.0f} dollars, average {q.net.sum() / max(1, q.trades.sum()) / 1000:+.2%}, all coins "
              f"{q.all_sum.sum() / q.all_n.sum() / 1000:+.2%}, quarters up {(q.net > 0).sum()} of {len(q)}, without best quarter {q.net.sum() - q.net.max():+.0f}")  # fmt: skip
    print("\nRISK, all trades: share whose loss reached this much of the position before exit")
    print(a.groupby("tf").worst.agg(over20=lambda x: (x > 0.2).mean(), over50=lambda x: (x > 0.5).mean(), over100=lambda x: (x > 1).mean()).round(3))


def self_check():
    def candles(rows, funding=0.0, step=3600):
        c = pd.DataFrame(rows, columns=["open", "high", "low", "close"], dtype=float)
        return c.assign(funding=funding, time=step * np.arange(len(c)), usd=1.0)

    def run(rows, enter, leave=(), reach=0.1, **k):
        v = [np.zeros(len(rows), int), np.zeros(len(rows), int), np.full(len(rows), reach)]
        for a, at in zip(v, (enter, dict(leave))):
            for i, s in at.items():
                a[i] = s
        return backtest(candles(rows, **k), v, 0)[0]

    flat = [100] * 4
    # Target in the entry candle, the rest at the open after the exit signal.
    (x,) = run([flat, [100, 112, 100, 111], [105] * 4, [104] * 4], {0: 1}, {2: 1})
    assert (x["entry"], x["exit"], x["hit"]) == (1, 3, 1) and np.isclose(x["gross"], 0.5 * 0.10 + 0.5 * 0.04)
    assert np.isclose(x["costs"], 0.0015 + 0.5 * 0.0005 * 1.10 + 0.5 * 0.0015 * 1.04)
    # Short: a candle opening beyond the target fills at its open; shorts receive funding on the part still open.
    (x,) = run([flat, flat, [80] * 4, [80] * 4], {0: -1}, {2: -1}, funding=0.01)
    assert np.isclose(x["gross"], 0.20) and np.isclose(x["funding"], 0.01 + 0.008) and x["closed"]
    # No new entry on the day of an exit; the signal on the first candle of the next day works. No such rule on 1d.
    rows = [flat] * 60
    always = dict.fromkeys(range(60), 1)
    assert [x["entry"] for x in run(rows, always, {5: 1})] == [1, 25]
    assert [x["entry"] for x in run(rows, always, {5: 1}, step=86400)] == [1, 7]
    assert [x["entry"] for x in run(rows, always, {23: 1})] == [1, 49]  # filled at 00:00, so all of day two is blocked

    # Signals against a slow candle-by-candle version written from the Pine file; future candles change nothing.
    rng = np.random.default_rng(3)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 5000)))
    before = np.r_[100, close[:-1]]
    c = candles(np.c_[before, np.maximum(before, close) * 1.004, np.minimum(before, close) * 0.996, close])
    v, n = plain_signals(c), len(c)
    h, l = c.high.to_numpy(), c.low.to_numpy()
    tr = [h[0] - l[0]] + [max(h[i] - l[i], abs(h[i] - close[i - 1]), abs(l[i] - close[i - 1])) for i in range(1, n)]

    def slow(src, k, alpha):
        out = [None] * (k - 1) + [sum(src[:k]) / k]
        for i in range(k, n):
            out.append(alpha * src[i] + (1 - alpha) * out[-1])
        return out

    e200, e20, e50 = (slow(close, k, 2 / (k + 1)) for k in (200, 20, 50))
    a10, a20 = slow(tr, 10, 1 / 10), slow(tr, 20, 1 / 20)
    up = dn = line = None
    was = (False, False)
    for i in range(9, n):
        mid = (h[i] + l[i]) / 2
        u, d = mid + FACTOR * a10[i], mid - FACTOR * a10[i]
        pu, pd_ = up, dn
        if pu is not None:
            d = d if d > pd_ or close[i - 1] < pd_ else pd_
            u = u if u < pu or close[i - 1] > pu else pu
        direction = 1 if pu is None else ((-1 if close[i] > u else 1) if line == pu else (1 if close[i] < d else -1))
        line, up, dn = (d if direction < 0 else u), u, d
        warm = i >= 200
        slope = i >= 219 and abs(e200[i] - e200[i - 20]) >= 0.5 * a20[i]
        ls = warm and slope and close[i] > e200[i] and direction < 0 and e20[i] > e50[i]
        ss = warm and slope and close[i] < e200[i] and direction > 0 and e20[i] < e50[i]
        assert v[0][i] == (1 if ls and was[0] else -1 if ss and was[1] else 0)
        if warm:
            assert v[1][i] == (1 if close[i] < e200[i] and direction > 0 else -1 if close[i] > e200[i] and direction < 0 else 0)
            assert np.isclose(v[2][i] * close[i], TARGET * a10[i])
        was = (ls, ss)
    assert (v[0] > 0).sum() > 100 and (v[0] < 0).sum() > 100
    e = c.copy()
    e.loc[4000:, ["open", "high", "low", "close"]] *= 1.5
    assert all((a[:4000] == b[:4000]).all() for a, b in zip(signals(c), signals(e)))
    if HA:  # against a slow Heikin Ashi loop, and the target distance in price
        opens, raw = [(c.open[0] + close[0]) / 2], c[["open", "high", "low", "close"]].to_numpy()
        for i in range(1, n):
            opens.append((opens[-1] + raw[i - 1].mean()) / 2)
        slow_ha = c.assign(open=opens, close=raw.mean(axis=1))
        slow_ha["high"], slow_ha["low"] = np.maximum(h, slow_ha[["open", "close"]].max(axis=1)), np.minimum(l, slow_ha[["open", "close"]].min(axis=1))
        want, got = plain_signals(slow_ha), signals(c)
        assert (want[0] == got[0]).all() and (want[1] == got[1]).all() and (got[0] != v[0]).any()
        assert np.allclose(want[2] * slow_ha.close, got[2] * close)
    trades, curve, _ = backtest(c, v, curve=True)
    assert np.isclose(curve[-1], sum(x["net"] for x in trades)) and len(trades) > 5
    assert not NOT_CRYPTO & {"ONDOUSD", "BNBUSD", "ARBUSD", "AVAXUSD", "SPXUSD", "BUSD"} and {"OILUSD", "SILVERUSD", "PAXGUSD", "XAUTUSD", "SOXLBUSD", "QQQXUSD"} <= NOT_CRYPTO
    print("Self-check passed, factor", FACTOR, "target", TARGET, "Heikin Ashi" if HA else "normal candles")


# At import, so the worker processes get the replacements too. Data from March 2024 comes from ema_cross_test.load.
cross_load, base.load = base.load, load
base.votes, base.backtest, base.self_check = signals, backtest, self_check
base.WARMUP, base.BAR = 200, 3.8
base.OUT = Path("reports/ema_supertrend") / (("mine" if MINE else "default") + ("_ha" if HA else ""))

if __name__ == "__main__":
    base.main()
    if "check" not in sys.argv:
        cross.extra()
        coins()
