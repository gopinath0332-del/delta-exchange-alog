#!/usr/bin/env python3
"""Long and short RSI + EMA test on all Delta coins at 1h, 2h and 4h. Plan fixed 2026-12-26 before any result.

SHORT     Enter when a candle closes below EMA 200 with RSI 14 below 30.
          Close when a candle closes above EMA 200 with RSI above 60 (both together).
LONG      Enter when a candle closes above EMA 200 with RSI above 70.
          Close when a candle closes below EMA 200 with RSI below 40 (both together).
          One position per coin. A closing candle that also meets the opposite entry flips the position.
          No stop. Fills at that candle's close.
SIZE, COSTS, DATA, RANKING FILTERS: as in short_rsi_ema200_test.py ($1,000 per trade, 1x, not reinvested;
          0.05% fee + 0.10% slippage per side; actual funding). Delta only.
CHECKS    a) holding one long or one short; b) same side and length, random start;
          c) the best 15 of the first half, followed through the second half; d) longs and shorts apart.

Run from the repo root:  venv/bin/python scratch/long_short_rsi_ema200_test.py
"""

from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from short_rsi_ema200_test import (
    DELTA,
    MIN_TRADES,
    MIN_VOLUME,
    SIDE_COST,
    TFS,
    WARMUP,
    load,
    resample,
)
from ta.momentum import rsi
from ta.trend import ema_indicator

OUT = Path("reports/long_short_rsi_ema200")


def backtest(close, high, low, funding, ema, r, short_exit=60, longs=True):
    """Trades and the running profit (fraction of one position) at every close."""
    enter = {-1: (close < ema) & (r < 30), 1: (close > ema) & (r > 70) & longs}
    leave = {
        -1: np.flatnonzero((close > ema) & (r > short_exit)),
        1: np.flatnonzero((close < ema) & (r < 40)),
    }
    low = np.where(low > 0, low, close)  # two known bad candles have a low of 0
    n, trades, curve, done, i = len(close), [], np.zeros(len(close)), 0.0, WARMUP
    while i < n - 1:
        side = -1 if enter[-1][i] else 1 if enter[1][i] else 0
        if not side:
            curve[i] = done
            i += 1
            continue
        k = np.searchsorted(leave[side], i + 1)
        closed = bool(k < len(leave[side]))
        x = int(leave[side][k]) if closed else n - 1
        path = close[i + 1 : x + 1] / close[i]
        paid = -side * np.cumsum(
            funding[i + 1 : x + 1] * path
        )  # longs pay positive funding, shorts receive it
        curve[i] = done - SIDE_COST
        curve[i + 1 : x + 1] = done - SIDE_COST + side * (path - 1) + paid
        gross, cost = side * (path[-1] - 1), SIDE_COST * (1 + path[-1])
        net = gross + paid[-1] - cost
        done += net
        curve[x] = done
        # what the same side and length earned on average from any starting candle
        held = x - i
        random = side * (np.mean(close[WARMUP + held :] / close[WARMUP : n - held]) - 1)
        worst = (
            high[i + 1 : x + 1].max() / close[i] - 1
            if side < 0
            else 1 - low[i + 1 : x + 1].min() / close[i]
        )
        trades.append(
            dict(
                side=side,
                entry=i,
                exit=x,
                closed=closed,
                gross=gross,
                funding=paid[-1],
                net=net,
                random=random,
                worst=worst,
            )
        )
        i = x  # the closing candle may open the opposite side
    curve[i:] = done
    return trades, curve


def job(task):
    symbol, contract_value = task
    d, rows, all_trades, old = load("delta", symbol, contract_value), [], [], []
    if d.empty:
        return rows, all_trades, old
    recent = d[d.time > d.time.iloc[-1] - 90 * 86400]
    volume = recent.usd.sum() / max(1, (recent.time.iloc[-1] - recent.time.iloc[0]) / 86400)
    for tf, hours in TFS.items():
        c = resample(d, hours)
        if len(c) <= WARMUP + 50:
            continue
        close, high, low, funding = (
            c[k].to_numpy(float) for k in ("close", "high", "low", "funding")
        )
        args = (
            close,
            high,
            low,
            funding,
            ema_indicator(c.close, 200).to_numpy(),
            rsi(c.close, 14).to_numpy(),
        )
        old += [
            dict(symbol=symbol, tf=tf, net=x["net"])
            for x in backtest(*args, short_exit=70, longs=False)[0]
        ]
        trades, curve = backtest(*args)
        t = c.time.to_numpy()
        for x in trades:
            x |= dict(
                symbol=symbol,
                tf=tf,
                entry_price=close[x["entry"]],
                exit_price=close[x["exit"]],
                days=(t[x["exit"]] - t[x["entry"]]) / 86400,
                entry_time=t[x["entry"]] + 3600 * hours,
                exit_time=t[x["exit"]] + 3600 * hours,
            )
        all_trades += trades
        used, path = curve[WARMUP:], close[WARMUP + 1 :] / close[WARMUP]
        move, paid, cost = (
            path[-1] - 1,
            (funding[WARMUP + 1 :] * path).sum(),
            SIDE_COST * (1 + path[-1]),
        )
        closed, mid = [x for x in trades if x["closed"]], len(used) // 2
        rows.append(
            dict(
                symbol=symbol,
                tf=tf,
                days=(t[-1] - t[WARMUP]) / 86400,
                volume=volume,
                trades=len(closed),
                wins=sum(x["net"] > 0 for x in closed),
                net=used[-1],
                long_net=sum(x["net"] for x in trades if x["side"] > 0),
                short_net=sum(x["net"] for x in trades if x["side"] < 0),
                open_net=sum(x["net"] for x in trades if not x["closed"]),
                without_best2=used[-1] - sum(sorted((x["net"] for x in trades), reverse=True)[:2]),
                drawdown=(np.maximum.accumulate(np.maximum(used, 0)) - used).max(),
                worst=max((x["worst"] for x in trades), default=0.0),
                hold_long=move - paid - cost,
                hold_short=-move + paid - cost,
                first_half=used[mid],
                second_half=used[-1] - used[mid],
            )
        )
    return rows, all_trades, old


def self_check():
    n, s = WARMUP + 14, WARMUP
    close, ema, r = np.full(n, 100.0), np.full(n, 110.0), np.full(n, 50.0)
    r[s + 1] = 20  # short at 100
    r[s + 2] = 65  # below the EMA: stay
    close[s + 3], ema[s + 3], r[s + 3] = 80, 79, 65  # close the short, RSI not above 70: flat
    r[s + 5] = 20  # short at 100
    close[s + 6 : s + 9], ema[s + 6 : s + 9], r[s + 6] = (
        120,
        90,
        75,
    )  # close and flip to long at 120
    close[s + 9], r[s + 9] = 90, 45  # below the EMA, RSI not below 40: stay
    close[s + 10], r[s + 10] = 60, 25  # close and flip to short at 60
    close[s + 11], ema[s + 11], r[s + 11] = 120, 90, 75  # close and flip to long at 120
    close[s + 12], r[s + 12] = 90, 35  # close, RSI not below 30: flat
    funding = np.zeros(n)
    funding[s + 2], funding[s + 7] = 0.01, 0.01
    trades, curve = backtest(close, close, close, funding, ema, r)
    assert [(x["side"], x["entry"] - s, x["exit"] - s) for x in trades] == [
        (-1, 1, 3),
        (-1, 5, 6),
        (1, 6, 10),
        (-1, 10, 11),
        (1, 11, 12),
    ]
    assert all(x["closed"] for x in trades)
    assert np.isclose(trades[0]["net"], 0.20 + 0.01 - 0.0015 * 1.8)
    assert np.isclose(trades[2]["net"], -0.50 - 0.01 - 0.0015 * 1.5) and np.isclose(
        trades[2]["worst"], 0.5
    )
    assert np.isclose(curve[-1], sum(x["net"] for x in trades))


def tstat(values, month):
    """Mean over its error, trades grouped by entry month because coins move together."""
    g = (values - values.mean()).groupby(month).sum()
    return values.mean() * len(values) / np.sqrt((g**2).sum() * len(g) / (len(g) - 1))


def summary(res, trades):
    for tf in TFS:
        d = res[res.tf == tf]
        print(f"\n== {tf}: {len(d)} coins")
        for name in (
            "net",
            "long_net",
            "short_net",
            "hold_long",
            "hold_short",
            "first_half",
            "second_half",
        ):
            print(
                f"  {name:12} mean {d[name].mean():+8.1%}  median {d[name].median():+8.1%}  above zero {(d[name] > 0).mean():.0%}"
            )
        for name, side in (("all", 0), ("long", 1), ("short", -1)):
            t = trades[(trades.tf == tf) & ((trades.side == side) | (side == 0))]
            month = pd.to_datetime(t.entry_time, unit="s").dt.strftime("%Y-%m")
            edge = t.gross - t.random
            print(
                f"  {name:5} {len(t):6} trades ({(~t.closed).sum()} open) before costs {t.gross.mean():+.2%} net {t.net.mean():+.2%} "
                f"(t {tstat(t.net, month):+.1f}) median {t.net.median():+.2%} wins {(t.net > 0).mean():.0%} | minus random "
                f"{edge.mean():+.2%} (t {tstat(edge, month):+.1f}) | held {t.days.median():.1f}d | against 20%+ "
                f"{(t.worst >= .2).mean():.0%}, largest {t.worst.max():.0%}"
            )


def main():
    self_check()
    products = pd.read_csv(DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index(
        "symbol"
    )
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(job, [(s, p.contract_value) for s, p in products.iterrows()]))
    res, trades, old = (pd.DataFrame([r for d in done for r in d[k]]) for k in range(3))
    saved = Path("reports/short_rsi_ema200/delta_trades.csv")
    if saved.exists():
        before = pd.read_csv(saved)
        assert len(before) == len(old) and np.allclose(
            before.net, old.net
        ), "short-only rules differ from the earlier test"
        print("Short-only rules reproduce the earlier test:", old.tf.value_counts().to_dict())
    OUT.mkdir(parents=True, exist_ok=True)
    trades.to_csv(OUT / "trades.csv", index=False)
    res["state"] = res.symbol.map(products.state)
    res.sort_values("net", ascending=False).to_csv(OUT / "all_coins.csv", index=False)
    summary(res, trades)

    ok = res[(res.state == "live") & (res.trades >= MIN_TRADES) & (res.volume >= MIN_VOLUME)]
    top = ok.sort_values("net", ascending=False).drop_duplicates("symbol").head(15).copy()
    for tf in TFS:
        top[f"net_{tf}"] = top.symbol.map(res[res.tf == tf].set_index("symbol").net)
    top["max_size"] = 0.05 * top.volume / 24 * top.tf.map(TFS)  # 5% of an average candle's volume
    top.to_csv(OUT / "top15.csv", index=False)
    print(
        f"\n{ok.symbol.nunique()} coins qualify; rows by timeframe {ok.tf.value_counts().to_dict()}"
    )
    print(top.drop(columns=["state"]).round(3).to_string(index=False))
    picked = trades.merge(top[["symbol", "tf"]])
    print(
        f"top 15: {picked[picked.worst >= .2].symbol.nunique()} coins with a 20%+ move against a trade, "
        f"{(picked.worst >= .2).sum()} of {len(picked)} trades"
    )

    print("\nBest 15 of the first half, then the second half (same filters):")
    for name, rows in [("best timeframe", ok)] + [(tf, ok[ok.tf == tf]) for tf in TFS]:
        first = rows.sort_values("first_half", ascending=False).drop_duplicates("symbol").head(15)
        print(
            f"  {name}: picked {first.first_half.mean():+.1%} then {first.second_half.mean():+.1%} (median "
            f"{first.second_half.median():+.1%}); all rows {rows.first_half.mean():+.1%} then {rows.second_half.mean():+.1%} "
            f"(median {rows.second_half.median():+.1%})"
        )
    print(
        "  rank correlation:",
        {
            tf: round(g.first_half.rank().corr(g.second_half.rank()), 2)
            for tf, g in ok.groupby("tf")
        },
    )


if __name__ == "__main__":
    main()
