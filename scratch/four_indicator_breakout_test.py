#!/usr/bin/env python3
"""Four-indicator breakout from ../nifty-strike-engine on crypto futures. Plan fixed 2026-12-26 before any result.

RULES     Closed normal candles (not Heikin-Ashi) at 1h, 2h and 4h, each a separate variant.
          Supertrend (ATR 10, factor 3.0, Wilder), RSI 14, Bollinger 20 / 2.0, and daily pivots from the
          previous full UTC day: P = (H+L+C)/3, R1 = 2P-L, S1 = 2P-H.
LONG      Supertrend up, RSI > 70, close > R1 and close > upper band.
SHORT     Supertrend down, RSI < 30, close < S1 and close < lower band.
EXIT      The candle where Supertrend flips against the position. No stop, no end-of-day exit.
          One position per coin, at most one entry per coin per UTC day. Fills at the signal candle's close.
SIZE      $1,000 per trade, 1x, not reinvested. 0.05% fee + 0.10% slippage per side, plus actual funding.
          Trades still open at the end are valued at the last price and reported separately.
DATA      Binance 2020-2024 and Delta 1 January 2025 to 25 December 2026 (2024 only warms up the indicators),
          delisted coins included, 2h and 4h built from 1h. Earlier tests used this data: it is not unseen.

CHOICES   - A candle belongs to the UTC day in which it starts, for the pivots and for the daily limit.
            A "full" day has all 24 hourly candles; after any other day there is no signal.
          - The closing candle may open the opposite side, if the daily limit allows it.
          - Every piece of history needs 200 candles before its first entry, as in the earlier tests.
          - A Binance coin with a hole of over a day is run as separate pieces (as in donchian_binance_test.py);
            a trade cut off by a hole counts as still open. Two Delta candles with a low of 0 are repaired.
          - "Random" is the average result of the same side and holding length over every possible starting
            candle of that coin in the test period, after the same costs and funding.

PASS MARK A timeframe passes only if ALL of these hold:
          1. the average trade after costs is above zero on Binance and on Delta;
          2. on all trades together, t (grouped by entry month) is at least 3.66;
          3. it beats random on Binance and on Delta;
          4. all trades together are still above zero without the best 3 coins
             (the same coin on both exchanges is one coin);
          5. closed trades alone make money, all trades together.
          Why 3.66: about 51 earlier variants in the scratch results (cross-coin rankings 27 with their look-back,
          hold and delay tables, the same on Binance 13, Donchian 2, short RSI 3, long/short RSI 3, trend sizing 2,
          profit exit 1), 225 momentum-rotation settings on the same Delta files (5 versions x 45), and these 3:
          about 279. The brief's bars are 2.81 for 10 variants, 3.29 for 50 and 3.66 for 200.

INFORMATION, cannot change the verdict: longs and shorts, years, no costs, largest fall, 20% moves against
          the entry, volume, and a control that enters on the Supertrend flip candle alone, with the same exit,
          daily limit and costs.
          Largest fall: from the highest to the lowest later value of the running total of all coins, open
          trades included, daily closes.

Run from the repo root (about 10 seconds):  venv/bin/python scratch/four_indicator_breakout_test.py [check]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from long_short_rsi_ema200_test import tstat
from short_rsi_ema200_test import (
    BINANCE,
    DELTA,
    LEFT_OUT,
    SIDE_COST,
    TFS,
    WARMUP,
    load,
    resample,
)
from ta.momentum import rsi
from ta.volatility import BollingerBands

OUT = Path("reports/four_indicator_breakout")
DELTA_START = int(pd.Timestamp("2025-01-01").timestamp())
DAY, STAKE, BAR = 86400, 1000, 3.66


def supertrend_up(high, low, close, length=10, factor=3.0):
    """True where Supertrend is up. Copied from strategies/rsi_supertrend_strategy.py: importing that
    file loads core.config, and it returns zeros on an error instead of failing."""
    n = len(close)
    before = np.r_[close[0], close[:-1]]
    tr = np.maximum(high - low, np.maximum(abs(high - before), abs(low - before)))
    atr = np.zeros(n)
    atr[: length - 1] = np.cumsum(tr[: length - 1]) / np.arange(1, length)
    atr[length - 1] = tr[:length].mean()
    for i in range(length, n):
        atr[i] = (atr[i - 1] * (length - 1) + tr[i]) / length
    mid = (high + low) / 2
    uppers, lowers, c = (mid + factor * atr).tolist(), (mid - factor * atr).tolist(), close.tolist()
    ub, lb = uppers[0], lowers[0]
    up = [c[0] > ub]
    for i in range(1, n):
        ub = uppers[i] if uppers[i] < ub or c[i - 1] > ub else ub
        lb = lowers[i] if lowers[i] > lb or c[i - 1] < lb else lb
        up.append(c[i] > lb if up[-1] else c[i] >= ub)
    return np.array(up)


def pivots(d):
    """R1 and S1 from each full UTC day, indexed by the day after it."""
    g = d.groupby(d.time // DAY).agg(
        n=("time", "size"), h=("high", "max"), l=("low", "min"), c=("close", "last")
    )
    g = g[g.n == 24]
    p = (g.h + g.l + g.c) / 3
    return pd.DataFrame({"r1": 2 * p - g.l, "s1": 2 * p - g.h}).set_axis(g.index + 1)


def signals(d, hours):
    """Candles, entries (1 long, -1 short, 0 none) and trend (1 up, -1 down) from hourly candles."""
    c = resample(d, hours)
    levels = pivots(d).reindex(c.time // DAY)
    close, r, bands = c.close, rsi(c.close, 14), BollingerBands(c.close, 20, 2.0)
    up = supertrend_up(*(c[k].to_numpy(float) for k in ("high", "low", "close")))
    long = up & (r > 70) & (close > levels.r1.values) & (close > bands.bollinger_hband())
    short = ~up & (r < 30) & (close < levels.s1.values) & (close < bands.bollinger_lband())
    return c, long.to_numpy(int) - short.to_numpy(int), np.where(up, 1, -1)


def backtest(c, enter, trend, start, random=True):
    """Trades, and the running profit (fraction of one position) at every close."""
    close, high, low, funding = (c[k].to_numpy(float) for k in ("close", "high", "low", "funding"))
    day = c.time.to_numpy() // DAY
    against = {side: np.flatnonzero(trend == -side) for side in (1, -1)}
    accrued = np.cumsum(funding * close)
    n, trades, curve, done, last_day, i = len(close), [], np.zeros(len(close)), 0.0, None, start
    while i < n - 1:
        side = enter[i]
        if not side or day[i] == last_day:
            curve[i] = done
            i += 1
            continue
        last_day = day[i]
        k = np.searchsorted(against[side], i + 1)
        closed = bool(k < len(against[side]))
        x = int(against[side][k]) if closed else n - 1
        path = close[i + 1 : x + 1] / close[i]
        paid = -side * np.cumsum(funding[i + 1 : x + 1] * path)  # longs pay positive funding
        curve[i] = done - SIDE_COST
        curve[i + 1 : x + 1] = done - SIDE_COST + side * (path - 1) + paid
        gross = side * (path[-1] - 1)
        net = gross + paid[-1] - SIDE_COST * (1 + path[-1])
        done += net
        curve[x] = done
        trade = dict(
            side=side, entry=i, exit=x, closed=closed, gross=gross, funding=paid[-1], net=net
        )
        trade["worst"] = (
            1 - low[i + 1 : x + 1].min() / close[i]
            if side > 0
            else high[i + 1 : x + 1].max() / close[i] - 1
        )
        if random:
            first, held = close[start : n - (x - i)], x - i
            ratio = np.mean(close[start + held :] / first)
            fee = np.mean((accrued[start + held :] - accrued[start : n - held]) / first)
            trade["random"] = side * (ratio - 1 - fee) - SIDE_COST * (1 + ratio)
        trades.append(trade)
        i = x  # the closing candle may open the opposite side
    curve[i:] = done
    return trades, curve


def flips(trend):
    """Control entries: the first candle of every new Supertrend direction."""
    return np.where(np.r_[False, trend[1:] != trend[:-1]], trend, 0)


def job(task):
    source, symbol, contract_value = task
    d, trades, curves, coverage = load(source, symbol, contract_value), [], [], []
    if d.empty:
        return trades, curves, coverage
    d.loc[d.low <= 0, "low"] = d[["open", "close"]].min(axis=1)
    pieces = (d.time.diff() > DAY).cumsum() if source == "binance" else np.zeros(len(d))
    for _, piece in d.groupby(pieces):
        for tf, hours in TFS.items():
            c = resample(piece, hours)
            start = max(WARMUP, int((c.time < DELTA_START).sum()) if source == "delta" else 0)
            if len(c) <= start + 50:
                continue
            c, enter, trend = signals(piece, hours)
            t, usual = c.time.to_numpy(), c.usd.rolling(20, min_periods=1).mean().to_numpy()
            has_pivot = (c.time // DAY).isin(pivots(piece).index)[start:]
            coverage.append(
                dict(
                    source=source,
                    symbol=symbol,
                    tf=tf,
                    candles=len(c) - start,
                    no_pivot=(~has_pivot).sum(),
                )
            )
            for rule, entries in (("four", enter), ("flip", flips(trend))):
                found, curve = backtest(c, entries, trend, start, random=rule == "four")
                for x in found:
                    i, j = x["entry"], x["exit"]
                    x |= dict(
                        rule=rule,
                        source=source,
                        symbol=symbol,
                        tf=tf,
                        coin=symbol.removesuffix("T").removesuffix("USD"),
                        entry_price=c.close[i],
                        exit_price=c.close[j],
                        days=(t[j] - t[i]) / DAY,
                        # signals are known when the candle ends
                        entry_time=t[i] + 3600 * hours,
                        exit_time=t[j] + 3600 * hours,
                        year=pd.Timestamp(t[i], unit="s").year,
                        month=pd.Timestamp(t[i], unit="s").strftime("%Y-%m"),
                        thin=STAKE > 0.05 * usual[i],
                    )
                trades += found
                daily = pd.Series(curve[start:]).groupby(t[start:] // DAY).last()
                curves.append(
                    pd.DataFrame(
                        dict(
                            rule=rule,
                            source=source,
                            tf=tf,
                            day=daily.index,
                            change=np.diff(daily, prepend=0.0),
                        )
                    )
                )
    return trades, curves, coverage


def self_check():
    def candles(close, wiggle=0.0, start=0):
        close = np.asarray(close, float)
        opens = np.r_[close[0], close[:-1]]
        return pd.DataFrame(
            dict(
                time=start + 3600 * np.arange(len(close)),
                open=opens,
                close=close,
                usd=1.0,
                funding=0.0,
                high=np.maximum(opens, close) * (1 + wiggle),
                low=np.minimum(opens, close) * (1 - wiggle),
            )
        )

    # Pivots: day 0 has high 110, low 90, close 100. Day 1 does not affect its own levels.
    d = candles([100.0] * 72)
    d.loc[5, "high"], d.loc[9, "low"] = 110, 90
    assert pivots(d).loc[1].tolist() == [110, 90]
    d.loc[30, ["high", "low"]] = 500, 1
    assert pivots(d).loc[1].tolist() == [110, 90] and pivots(d).loc[2].tolist() != [110, 90]
    assert 1 not in pivots(d.drop(3)).index  # day 0 is not full

    # Future candles never change past signals; every entry meets its four conditions.
    rng = np.random.default_rng(1)
    noise = rng.normal(0, 0.01, 6000) + 0.004 * np.sign(np.sin(np.arange(6000) / 60))
    d = candles(100 * np.exp(np.cumsum(noise)), 0.003)
    for hours in TFS.values():
        c, enter, trend = signals(d, hours)
        assert (enter == 1).sum() > 10 and (enter == -1).sum() > 10 and (enter * trend >= 0).all()
        for i in np.flatnonzero(enter):
            old = d[d.time // DAY == c.time[i] // DAY - 1]
            p = (old.high.max() + old.low.min() + old.close.iloc[-1]) / 3
            last = c.close[i - 19 : i + 1]
            edge = last.mean() + enter[i] * 2 * last.std(ddof=0)
            level = 2 * p - (old.low.min() if enter[i] > 0 else old.high.max())
            assert enter[i] * (c.close[i] - edge) > 0 and enter[i] * (c.close[i] - level) > 0
        for cut in (3001, 3014, 4507):  # inside a day and inside a 4h candle
            e = d.copy()
            e.loc[cut:, ["open", "high", "low", "close"]] *= rng.uniform(0.3, 3, (len(d) - cut, 1))
            known = cut // hours  # candles finished before the change
            _, enter2, trend2 = signals(e, hours)
            assert (enter[:known] == enter2[:known]).all() and (
                trend[:known] == trend2[:known]
            ).all()
            assert (trend[known:] != trend2[known:]).any()

    # One long and one short by hand, $1,000 each, one candle a day.
    c = candles([100, 100, 110, 120, 90, 80, 100])
    c["time"] *= 24
    c.loc[[1, 2], "funding"], c.loc[5, "funding"] = [
        9.0,
        0.01,
    ], 0.02  # the entry candle's funding is not paid
    trades, curve = backtest(
        c, np.array([0, 1, 0, 0, -1, 0, 0]), np.array([1, 1, 1, 1, -1, -1, 1]), 0
    )
    long, short = trades
    assert (long["entry"], long["exit"], short["entry"], short["exit"]) == (1, 4, 4, 6)
    # long: -100 price, -11 funding (1% of $1,100), -1.50 and -1.35 costs
    assert np.isclose(1000 * long["net"], -113.85) and np.isclose(long["worst"], 0.10)
    # short at 90: -111.11 price, +17.78 funding (2% of $888.89), -1.50 and -1.67 costs
    assert np.isclose(1000 * short["net"], -96.5) and np.isclose(curve[-1], -0.21035)
    # random starts for the 3-candle long by hand: entries at 100, 100, 110, 120
    starts = [(120, 9.0 * 100 + 0.01 * 110), (90, 0.01 * 110), (80, 0.02 * 80), (100, 0.02 * 80)]
    by_hand = [
        (e - f) / b - 1 - 0.0015 * (1 + e / b) for (e, f), b in zip(starts, (100, 100, 110, 120))
    ]
    assert np.isclose(long["random"], np.mean(by_hand))

    # Daily limit: exit and a new signal on the same day are not traded, the next day is.
    c, trend = candles([100.0] * 60), np.ones(60, int)
    enter = np.zeros(60, int)
    enter[[2, 8, 20, 26]], trend[5:7] = 1, -1
    assert [x["entry"] for x in backtest(c, enter, trend, 0)[0]] == [2, 26]
    assert [x["closed"] for x in backtest(c, enter, trend, 0)[0]] == [True, False]
    print("Self-check passed")


def inr(value, decimals=0):
    """Indian digit grouping: 12,34,567."""
    whole, _, rest = f"{abs(value):.{decimals}f}".partition(".")
    head, tail = whole[:-3], whole[-3:]
    while head:
        head, tail = head[:-2], f"{head[-2:]},{tail}"
    return ("-" if value < 0 else "") + tail + (f".{rest}" if rest else "")


def difference(a, b):
    """Average of a minus average of b, and its t with trades grouped by entry month."""
    gap = a.net.mean() - b.net.mean()
    parts = [((x.net - x.net.mean()) / len(x)).groupby(x.month).sum() for x in (a, b)]
    g = parts[0].sub(parts[1], fill_value=0)
    return gap, gap / np.sqrt((g**2).sum() * len(g) / (len(g) - 1))


def row(t):
    closed, wins, losses = t[t.closed], t.net[t.net > 0], t.net[t.net <= 0]
    out = dict(
        coins=t.symbol.nunique(), trades=len(t), still_open=(~t.closed).sum(), net=t.net.mean(), t=tstat(t.net, t.month),
        median=t.net.median(), closed_net=closed.net.mean(), closed_total=STAKE * closed.net.sum(),
        open_total=STAKE * t.net[~t.closed].sum(), total=STAKE * t.net.sum(),
        no_costs=t.gross.mean(), no_costs_t=tstat(t.gross, t.month), funding=t.funding.mean(),
        win_rate=len(wins) / len(t), avg_win=wins.mean(), avg_loss=losses.mean(), days=t.days.median(),
        against20=(t.worst >= 0.2).mean(), worst=t.worst.max(), thin=t.thin.mean(),
        not_thin_net=t.net[~t.thin.astype(bool)].mean(),
    )  # fmt: skip
    if t.random.notna().all():
        edge = t.net - t.random
        best = t.groupby("coin").net.sum().nlargest(3)
        out |= dict(
            random=t.random.mean(),
            edge=edge.mean(),
            edge_t=tstat(edge, t.month),
            without3=t.net[~t.coin.isin(best.index)].mean(),
            best3=" ".join(best.index),
        )
    return out


def main():
    self_check()
    if "check" in sys.argv:
        return
    products = pd.read_csv(DELTA / "delta_crypto_data_1H_from_2024/_products.csv")
    tasks = [("delta", p.symbol, p.contract_value) for p in products.itertuples()]
    names = sorted(p.name.removesuffix("_1h.csv") for p in (BINANCE / "1hour").glob("*_1h.csv"))
    tasks += [("binance", s, 1.0) for s in names if s not in LEFT_OUT]
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(job, tasks))
    trades = pd.DataFrame([t for d in done for t in d[0]])
    curves = pd.concat([c for d in done for c in d[1]])
    coverage = (
        pd.DataFrame([c for d in done for c in d[2]])
        .groupby(["source", "tf"])[["candles", "no_pivot"]]
        .sum()
    )

    rows, years, marks = [], [], []
    for (rule, tf), all_t in trades.groupby(["rule", "tf"]):
        for source in ("binance", "delta", "all"):
            t = all_t if source == "all" else all_t[all_t.source == source]
            for side, s in (("all", t), ("long", t[t.side == 1]), ("short", t[t.side == -1])):
                rows.append(dict(rule=rule, tf=tf, source=source, side=side) | row(s))
            if source != "all":
                c = curves[(curves.rule == rule) & (curves.tf == tf) & (curves.source == source)]
                total = c.groupby("day").change.sum().cumsum()
                change = pd.concat([pd.Series(1, t.entry_time), pd.Series(-1, t.exit_time)])
                rows[-3] |= dict(
                    largest_fall=STAKE * (total.cummax().clip(lower=0) - total).max(),
                    most_open=change.groupby(level=0).sum().sort_index().cumsum().max(),
                )
                assert np.isclose(total.iloc[-1], t.net.sum())
                for (year, side), y in t.groupby(["year", "side"]):
                    years.append(
                        dict(
                            rule=rule,
                            tf=tf,
                            source=source,
                            year=year,
                            side=side,
                            trades=len(y),
                            net=y.net.mean(),
                            total=STAKE * y.net.sum(),
                        )
                    )
    rows = pd.DataFrame(rows).set_index(["rule", "tf", "source", "side"])
    control = []
    for tf in TFS:
        b, d, a = (rows.loc[("four", tf, s, "all")] for s in ("binance", "delta", "all"))
        ok = [
            b.net > 0 and d.net > 0,
            a.t >= BAR,
            b.edge > 0 and d.edge > 0,
            a.without3 > 0,
            a.closed_total > 0,
        ]
        marks.append(
            dict(tf=tf, t=a.t)
            | {f"mark{i + 1}": bool(k) for i, k in enumerate(ok)}
            | dict(passed=all(ok))
        )
        four, flip = (trades[(trades.rule == r) & (trades.tf == tf)] for r in ("four", "flip"))
        for source in ("binance", "delta", "all"):
            pick = lambda x: x if source == "all" else x[x.source == source]
            gap, t = difference(pick(four), pick(flip))
            control.append(
                dict(
                    tf=tf,
                    source=source,
                    four=pick(four).net.mean(),
                    flip=pick(flip).net.mean(),
                    gap=gap,
                    t=t,
                )
            )
    marks, years, control = pd.DataFrame(marks), pd.DataFrame(years), pd.DataFrame(control)

    OUT.mkdir(parents=True, exist_ok=True)
    trades[trades.rule == "four"].to_csv(OUT / "trades.csv", index=False)
    rows.to_csv(OUT / "summary.csv")
    years.to_csv(OUT / "by_year.csv", index=False)
    marks.to_csv(OUT / "pass_marks.csv", index=False)
    control.to_csv(OUT / "control.csv", index=False)
    trades[trades.rule == "four"].groupby(["tf", "source", "symbol"]).net.agg(
        ["size", "mean", "sum"]
    ).to_csv(OUT / "coins.csv")

    pd.set_option("display.width", 250, "display.max_columns", 60, "display.max_rows", 500)
    share = lambda v: f"{v:+.2%}"
    print("\nPASS MARKS\n", marks.round(2).to_string(index=False))
    show = {
        k: share
        for k in (
            "net",
            "median",
            "closed_net",
            "no_costs",
            "funding",
            "avg_win",
            "avg_loss",
            "random",
            "edge",
            "without3",
            "not_thin_net",
            "win_rate",
            "against20",
            "worst",
            "thin",
        )
    }
    show |= {
        k: inr
        for k in (
            "trades",
            "still_open",
            "closed_total",
            "open_total",
            "total",
            "largest_fall",
            "most_open",
        )
    }
    show |= {k: "{:.2f}".format for k in ("t", "no_costs_t", "edge_t", "days")}
    for rule in ("four", "flip"):
        part = rows.loc[rule].copy()
        for k, f in show.items():
            part[k] = [f(v) if pd.notna(v) else "" for v in part[k]]
        print(f"\nSUMMARY, {rule} (money in $)\n", part.T.to_string())
    print(
        "\nFOUR INDICATORS MINUS FLIP ALONE\n",
        control.to_string(index=False, formatters={k: share for k in ("four", "flip", "gap")}),
    )
    y = years[years.rule == "four"].pivot_table(index=["tf", "side"], columns="year", values="net")
    print("\nAVERAGE TRADE AFTER COSTS BY ENTRY YEAR\n", y.map(share).to_string())
    print(
        "\nCandles without a full previous day\n",
        (coverage.no_pivot / coverage.candles).map("{:.2%}".format).to_string(),
    )


if __name__ == "__main__":
    main()
