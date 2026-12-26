#!/usr/bin/env python3
"""Long-only EMA cross on Delta coins, BTC first. EMA 10/20, or the lengths given. Plan fixed 2026-12-26 before any result.

RULES     The user's idea, not tuned, on normal candles at 1h, 2h, 4h and 1d.
          EMA 10 of the close crosses above EMA 20: buy. It crosses back below: sell. Never short.
          The same rule exists as strategies/ema_cross_strategy.py and pine/btc-ema-cross.pine, there long and short.
STOP      The idea names none, so the main version has none. "stop" adds the live bot's 5% cap, information only.
FILLS     A cross at a close fills at the next open.
DATA      From 1 March 2024: BTC has almost no trades before (721 of 744 hours of January 2024 are empty).
          100 candles warm-up instead of 200, as 200 days would waste too much of 1d; EMA 20 has settled by then.
REST      Size, costs, funding, coins, pass marks and shifted-signal control as in weighted_vote_test.py, but the t bar
          is 3.8 because about 427 variants came before. 10/20 is about variants 428 to 435.
50/100    Asked for by the user after seeing 10/20, so it is a second try on the same data (variants 436 to 443).
          Same rules and marks. Warm-up 200 candles, as EMA 100 needs longer to settle. BTC keeps its 1 June 2024 start.
          Found before the run: 92 days do not settle EMA 100 on BTC 1d (a trade in July 2024 goes missing), so its averages
          start from older Binance daily closes. All trades and prices are Delta's.
above200  Asked for by the user after seeing 50/100 (variants 444 to 451). The buy also needs the close of the cross candle
          above EMA 200. A cross below it is skipped, with no late entry. Exits do not change. Warm-up stays 200
          candles, so every trade is also a 50/100 trade and kept and skipped ones can be compared.

BTC       Traded from 1 June 2024 on every timeframe, so all four and buy-and-hold cover the same days.
PASS MARK A timeframe passes on BTC only if ALL of these hold (halves split at 1 July 2025, by entry):
          1. profit after costs in both halves;            2. t (by entry month) at least 3.8;
          3. more profit than 95% of 1,000 shifted copies; 4. still a profit without the best 2 trades;
          5. more profit and a smaller worst fall than buying and holding BTC.

Run from the repo root:  venv/bin/python scratch/ema_cross_test.py [check] [50/100] [above200] [stop]
"""

import sys
from functools import partial
from pathlib import Path

import numpy as np
import pandas as pd
import sma_cross_test as engine
import yaml

base = engine.base
FAST, SLOW = next(([int(n) for n in a.split("/")] for a in sys.argv[1:] if "/" in a), (10, 20))
STOP, TREND = 0.05 if "stop" in sys.argv else None, "above200" in sys.argv
DATA_START, BTC_START = (int(pd.Timestamp(d).timestamp()) for d in ("2024-03-01", "2024-06-01"))


def crosses(c):
    """Per candle: 1 cross up, -1 cross down, 0 none. Equal averages keep the last side."""
    ema = lambda n: c.close.ewm(span=n, adjust=False).mean()
    gap = ema(FAST) - ema(SLOW)
    side = np.sign(gap.where(gap.abs() > 1e-9 * c.close, 0)).replace(0, np.nan).ffill().fillna(0)
    last = side.shift(1, fill_value=0)
    return [np.where((side != last) & (last != 0), side, 0).astype(int)]


def signals(c):
    """Crosses, without the buys below EMA 200 when that filter is on."""
    (v,) = crosses(c)
    return [np.where((v > 0) & (c.close <= c.close.ewm(span=200, adjust=False).mean()), 0, v) if TREND else v]


def load(*args):
    d = plain_load(*args)
    return d[d.time >= DATA_START]


def compounded(trades, line, start, n):
    """Value of 1 at every close when each trade uses the whole account."""
    value, account, done, at = np.ones(n), 1.0, 0.0, start
    for x in trades:
        value[at : x["entry"]] = account
        value[x["entry"] : x["exit"]] = account * (1 + np.array(line[x["entry"] - start : x["exit"] - start]) - done)
        account, done, at = account * (1 + x["net"]), done + x["net"], x["exit"]
    value[at:] = account
    return value[start:]


def worst_fall(value):
    top = np.maximum.accumulate(np.r_[1, value])[1:]
    return (1 - value / top).max()


def btc():
    products = pd.read_csv(base.DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
    d, rows, years, curves = load("delta", "BTCUSD", products.contract_value["BTCUSD"]), {}, {}, {}
    pct = lambda v: f"{v:+.2%}"
    for tf, hours in base.TFS.items():
        c = base.resample(d, hours)
        t, v = c.time.to_numpy(), signals(c)
        if tf == "1d":
            old = pd.read_csv("../backtest-data/crypto-futures-binance/daily/BTCUSDT_1d.csv")
            v = [signals(pd.concat([old[old.time < t[0]], c]))[0][-len(c) :]]
        start = int(np.searchsorted(t, BTC_START))
        found, line, _ = base.backtest(c, v, start=start, curve=True)
        x = pd.DataFrame(found)
        when = pd.to_datetime(t[x.entry], unit="s")
        first = t[x.entry] < base.SPLIT
        value = compounded(found, line, start, len(c))
        path = c.close.to_numpy()[start:] / c.open[start]
        hold = path - base.SIDE_COST - (c.funding.to_numpy()[start:] * path).cumsum()
        hold[-1] -= base.SIDE_COST * path[-1]
        used, rng = v[0][start:], np.random.default_rng(7)
        shifted = []
        for shift in rng.integers(20, len(used) - 19, 1000):
            moved = [np.r_[np.zeros(start, int), np.roll(used, shift)]]
            shifted.append(sum(y["net"] for y in base.backtest(c, moved, start=start)[0]))
        net, total = x.net, x.net.sum()
        t_stat, beaten = base.tstat(net, when.strftime("%Y-%m")), np.mean(total > np.array(shifted))
        halves = net[first].sum(), net[~first].sum()
        without2, fixed = total - net.nlargest(2).sum(), 1 + np.array(line)
        ok = [min(halves) > 0, t_stat >= base.BAR, beaten >= 0.95, without2 > 0,
              value[-1] > hold[-1] and worst_fall(value) < worst_fall(hold)]  # fmt: skip
        rows[tf] = {
            "trades": len(x), "win rate": f"{(net > 0).mean():.0%}", "avg trade": pct(net.mean()), "median": pct(net.median()),
            "avg win": pct(net[net > 0].mean()), "avg loss": pct(net[net <= 0].mean()), "best": pct(net.max()), "worst": pct(net.min()),
            "days held": round(((t[x.exit] - t[x.entry]) / 86400).mean(), 1),
            "in market": f"{sum(x.exit - x.entry) / (len(c) - start):.0%}",
            "total, $1,000 a trade": base.inr(1000 * total), "before costs and funding": base.inr(1000 * x.gross.sum()),
            "fees and slippage": base.inr(1000 * x.costs.sum()), "funding": base.inr(1000 * x.funding.sum()),
            "largest fall, $1,000 a trade": base.inr(1000 * (np.maximum.accumulate(np.maximum(fixed, 1)) - fixed).max()),
            "compounded": pct(value[-1] - 1), "worst fall": pct(-worst_fall(value)),
            "hold": pct(hold[-1] - 1), "hold worst fall": pct(-worst_fall(hold)),
            "before / from 1 July 2025": " / ".join(base.inr(1000 * h) for h in halves),
            "t": round(t_stat, 2), "t before costs": round(base.tstat(x.gross, when.strftime("%Y-%m")), 2),
            "without best 2": base.inr(1000 * without2), "shifted average": base.inr(1000 * np.mean(shifted)),
            "beats shifted": f"{beaten:.0%}", "marks 1-5": " ".join("yes" if k else "no" for k in ok), "open at end": int((~x.closed).sum()),
        }  # fmt: skip
        g = net.groupby(when.year)
        years[tf] = (g.sum() * 1000).map(base.inr) + g.size().map(" ({})".format)
        curves[tf] = pd.Series(value, pd.to_datetime(t[start:], unit="s")).resample("W").last()
        curves["hold"] = pd.Series(hold, pd.to_datetime(t[start:], unit="s")).resample("W").last()
    print("\n===== BTC, 1 June 2024 to 25 December 2026 =====\n", pd.DataFrame(rows).to_string())
    print("\nBy entry year, total of $1,000 trades (trades)\n", pd.DataFrame(years).to_string())
    base.OUT.mkdir(parents=True, exist_ok=True)
    pd.DataFrame(curves).round(4).to_csv(base.OUT / "btc_weekly_value.csv")


def extra():
    """What the shared report lacks: years and the live coins."""
    a = pd.read_csv(base.OUT / "trades.csv")
    a["year"] = pd.to_datetime(a.entry_time, unit="s").dt.year
    show = lambda x: f"{x.mean():+.2%} ({base.inr(len(x))})"
    print("\nBy entry year, average trade (trades)\n", a.groupby(["year", "tf"]).net.apply(show).unstack().to_string())
    live = yaml.safe_load(open("config/settings.yaml"))["multi_coin"]["donchian_channel"]["symbols"]
    live = [s["symbol"] if isinstance(s, dict) else s for s in live]
    b = a[a.symbol.isin(live)]
    print("\nLive coins, total of $1,000 trades\n", (b.pivot_table(index="symbol", columns="tf", values="net", aggfunc="sum", margins=True) * 1000).round(0).to_string())  # fmt: skip
    c, g = pd.read_csv(base.OUT / "all_coins.csv"), a.groupby(["symbol", "tf"]).net
    c = c.join(pd.DataFrame(dict(win=g.agg(lambda x: (x > 0).mean()), avg=g.mean())), on=["symbol", "tf"])
    c = c[(c.state == "live") & (c.trades >= base.MIN_TRADES) & (c.volume >= base.MIN_VOLUME)].sort_values("net", ascending=False)
    c = c[["symbol", "tf", "trades", "win", "avg", "net", "without_best2", "first_half", "second_half", "hold_long"]].round(4)
    print("\nTOP 10, best timeframe of each coin (1 = $1,000)\n", c.drop_duplicates("symbol").head(10).to_string(index=False))
    print("\nTOP 10 on each timeframe\n", c.groupby("tf").head(10).sort_values(["tf", "net"], ascending=[True, False]).to_string(index=False))


def self_check():
    engine_check()
    rng = np.random.default_rng(6)
    close = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 3000)))
    frame = lambda x: pd.DataFrame(dict(open=x, high=x * 1.004, low=x * 0.996, close=x, funding=0.0001, time=3600 * np.arange(len(x)), usd=1.0))
    c, fast, slow, side, want = frame(close), close[0], close[0], 0, []
    v = crosses(c)[0]
    for i, p in enumerate(close):
        fast, slow = fast + 2 / (FAST + 1) * (p - fast), slow + 2 / (SLOW + 1) * (p - slow)
        now = 1 if fast > slow else -1 if fast < slow else side
        if side and now != side:
            want.append((i, now))
        side = now
    assert want == [(i, v[i]) for i in np.flatnonzero(v)] and len(want) > 20
    e = c.copy()
    e.loc[2000:, "close"] *= 1.5
    assert (crosses(e)[0][:2000] == v[:2000]).all()
    # The filter against a slow loop, on a series long enough to hold crosses below EMA 200.
    long = 100 * np.exp(np.cumsum(rng.normal(0, 0.012, 20000)))
    raw = crosses(frame(long))[0]
    trend, keep = long[0], raw.copy()
    for i, p in enumerate(long):
        trend += 2 / 201 * (p - trend)
        if TREND and raw[i] > 0 and p <= trend:
            keep[i] = 0
    assert (signals(frame(long))[0] == keep).all() and (not TREND or 0 < (keep > 0).sum() < (raw > 0).sum())
    # Averages that fade to equal on flat candles are not a cross, and neither is falling again from there.
    down = np.r_[np.linspace(100, 80, 50), np.full(1500, 80.0)]
    assert not crosses(frame(np.r_[down, np.linspace(79, 60, 30)]))[0].any()
    assert np.flatnonzero(crosses(frame(np.r_[down, np.linspace(81, 99, 30)]))[0]).tolist() == [1550]
    # Only longs; the account curve ends at the product of the trades.
    trades, line, _ = base.backtest(c, [v], start=150, curve=True)
    assert len(trades) > 10 and all(x["side"] == 1 for x in trades)
    value = compounded(trades, line, 150, len(c))
    assert np.isclose(value[-1], np.prod([1 + x["net"] for x in trades])) and len(value) == 2850
    assert np.isclose(worst_fall(np.array([1.1, 0.88, 1.2])), 0.2) and np.isclose(worst_fall(np.array([0.9, 1])), 0.1)
    print("Self-check passed, EMA", FAST, SLOW, "above 200:", TREND, "stop:", STOP)


# At import, so the worker processes get the replacements too.
engine_check, plain_load = engine.self_check, base.load
base.load, base.WARMUP, base.BAR = load, max(100, 2 * SLOW), 3.8
base.TFS = base.TFS | {"1d": 24}
base.votes, base.self_check = signals, self_check
base.backtest = partial(engine.backtest, start=base.WARMUP, flip=True, stop_loss=STOP, shorts=False)
base.OUT = Path("reports/ema_cross") / (("" if SLOW == 20 else f"{FAST}_{SLOW}_") + ("above200_" if TREND else "") + ("stop" if STOP else "main"))

if __name__ == "__main__":
    if "check" not in sys.argv:
        self_check()
        btc()
    base.main()
    if "check" not in sys.argv:
        extra()
