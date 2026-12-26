#!/usr/bin/env python3
"""Short-only RSI + EMA test on all coins at 1h, 2h and 4h. Plan fixed 2026-12-26 before any result.

RULE      Short when a candle closes below EMA 200 with RSI 14 below 30. Close it when a candle closes
          above EMA 200 with RSI above 70 (both together). No stop. Fills at that candle's close.
DATA      Delta: all perpetuals, delisted included, listing to 25 December 2026. 2h and 4h are built
          from 1h (UTC). `binance` as argument: the 2020-2024 history instead, as a second check.
SIZE      The same $1,000 short every trade, no leverage, profits not reinvested. Returns are % of $1,000.
COSTS     0.05% fee + 0.10% slippage per side, plus the actual hourly funding.
RANKING   One row per coin, its best timeframe by net return. Only coins still trading, with at least
          5 closed trades on that timeframe and $25,000 average daily volume over the last 90 days.
CHECKS    a) just holding one short over the same period; b) the same trades started at random times;
          c) the best 15 of the first half, followed through the second half.

Run from the repo root:  venv/bin/python scratch/short_rsi_ema200_test.py [binance]
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd
from ta.momentum import rsi
from ta.trend import ema_indicator

DELTA = Path("../backtest-data/crypto-futures")
BINANCE = Path("../backtest-data/crypto-futures-binance")
OUT = Path("reports/short_rsi_ema200")
LEFT_OUT = {"DEFIUSDT", "BTCDOMUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT", "USDCUSDT"}
TFS = {"1h": 1, "2h": 2, "4h": 4}
SIDE_COST = 0.0005 + 0.0010
WARMUP, MIN_TRADES, MIN_VOLUME = 200, 5, 25_000


def load(source, symbol, contract_value):
    """Hourly candles with `usd` volume and `funding` (fraction of notional for that hour)."""
    if source == "delta":
        d = pd.read_csv(DELTA / f"delta_crypto_data_1H_from_2024/{symbol}_1h.csv")
        d["usd"] = d.volume * d.close * contract_value
        d = d[(d.volume > 0).cummax()]  # flat candles before the first real trade
        path = DELTA / f"delta_funding_1H_from_2024/{symbol}_1h.csv"
        f = pd.read_csv(path) if path.exists() else pd.DataFrame({"time": [], "funding_rate_pct_8h": []})
        rate = f.set_index("time").funding_rate_pct_8h / 100 / 8
    else:
        d = pd.read_csv(BINANCE / f"1hour/{symbol}_1h.csv")
        d["usd"] = d.quote_volume
        d = d[d.volume > 0]  # dead coins continue as flat candles
        path = BINANCE / f"funding-8h/{symbol}_funding.csv"
        f = pd.read_csv(path) if path.exists() else pd.DataFrame({"time": [], "funding_rate": []})
        rate = f.set_index(f.time // 3600 * 3600).funding_rate
    d = d[d.close > 0].sort_values("time").drop_duplicates("time")
    d["funding"] = d.time.map(rate.groupby(level=0).sum()).fillna(0.0)
    return d


def resample(d, hours):
    if hours == 1:
        return d.reset_index(drop=True)
    g = d.groupby(d.time // (3600 * hours) * 3600 * hours)
    out = g.agg({"open": "first", "high": "max", "low": "min", "close": "last", "usd": "sum", "funding": "sum"})
    if d.time.iloc[-1] + 3600 < out.index[-1] + 3600 * hours:
        out = out.iloc[:-1]  # last candle not finished
    return out.rename_axis("time").reset_index()


def backtest(close, high, funding, ema, r):
    """Trades and the running profit (fraction of one position) at every close."""
    enter, leave = (close < ema) & (r < 30), (close > ema) & (r > 70)
    n, trades, curve, done, i = len(close), [], np.zeros(len(close)), 0.0, WARMUP
    while i < n - 1:
        if not enter[i]:
            curve[i] = done
            i += 1
            continue
        later = np.flatnonzero(leave[i + 1 :])
        x = i + 1 + later[0] if len(later) else n - 1
        path = close[i + 1 : x + 1] / close[i]
        paid = np.cumsum(funding[i + 1 : x + 1] * path)  # a short receives positive funding
        curve[i] = done - SIDE_COST
        curve[i + 1 : x + 1] = done - SIDE_COST + 1 - path + paid
        gross = 1 - path[-1]
        cost = SIDE_COST * (1 + path[-1])
        done += gross + paid[-1] - cost
        curve[x] = done
        # what a short of the same length earned on average from any starting candle
        k = x - i
        random = 1 - np.mean(close[WARMUP + k :] / close[WARMUP : n - k])
        trades.append(dict(entry=i, exit=x, closed=bool(len(later)), gross=gross, funding=paid[-1],
                           net=gross + paid[-1] - cost, random=random,
                           worst=high[i + 1 : x + 1].max() / close[i] - 1))
        i = x + 1  # one candle later: the exit candle has RSI above 70, so it cannot be an entry
    curve[i:] = done
    return trades, curve


def job(task):
    source, symbol, contract_value = task
    d, rows, all_trades = load(source, symbol, contract_value), [], []
    if d.empty:
        return rows, all_trades
    recent = d[d.time > d.time.iloc[-1] - 90 * 86400]
    volume = recent.usd.sum() / max(1, (recent.time.iloc[-1] - recent.time.iloc[0]) / 86400)
    for tf, hours in TFS.items():
        c = resample(d, hours)
        if len(c) <= WARMUP + 50:
            continue
        close = c.close.to_numpy(float)
        trades, curve = backtest(close, c.high.to_numpy(float), c.funding.to_numpy(float),
                                 ema_indicator(c.close, 200).to_numpy(), rsi(c.close, 14).to_numpy())
        t = c.time.to_numpy()
        for x in trades:
            x |= dict(symbol=symbol, tf=tf, entry_price=close[x["entry"]], exit_price=close[x["exit"]],
                      days=(t[x["exit"]] - t[x["entry"]]) / 86400,
                      # signals are known when the candle ends
                      entry_time=t[x["entry"]] + 3600 * hours, exit_time=t[x["exit"]] + 3600 * hours)
        all_trades += trades
        used = curve[WARMUP:]
        path = close[WARMUP + 1 :] / close[WARMUP]
        hold = 1 - path[-1] + (c.funding.to_numpy()[WARMUP + 1 :] * path).sum() - SIDE_COST * (1 + path[-1])
        closed = [x for x in trades if x["closed"]]
        mid = len(used) // 2
        rows.append(dict(
            symbol=symbol, tf=tf, days=(t[-1] - t[WARMUP]) / 86400, volume=volume,
            trades=len(closed), wins=sum(x["net"] > 0 for x in closed),
            net=used[-1], closed_net=sum(x["net"] for x in closed),
            open_net=sum(x["net"] for x in trades if not x["closed"]),
            gross=sum(x["gross"] for x in trades), random=sum(x["random"] for x in trades),
            drawdown=(np.maximum.accumulate(np.maximum(used, 0)) - used).max(),
            worst=max((x["worst"] for x in trades), default=0.0), hold=hold,
            first_half=used[mid], second_half=used[-1] - used[mid],
        ))
    return rows, all_trades


def self_check():
    n = WARMUP + 8
    close, ema, r = np.full(n, 100.0), np.full(n, 110.0), np.full(n, 50.0)
    s = WARMUP
    r[s - 1] = 20  # before the warm-up ends: ignored
    r[s + 1] = 20  # entry at 100
    r[s + 3], close[s + 3] = 75, 90  # RSI above 70 but below the EMA: stay
    close[s + 4] = 111  # above the EMA but RSI 50: stay
    close[s + 5], r[s + 5], ema[s + 5] = 80, 75, 79  # both: exit at 80
    funding = np.zeros(n)
    funding[s + 1], funding[s + 2] = 9.0, 0.01  # the entry candle's own funding is not earned
    trades, curve = backtest(close, close, funding, ema, r)
    assert len(trades) == 1 and trades[0]["closed"]
    x = trades[0]
    assert (x["entry"], x["exit"]) == (s + 1, s + 5)
    assert np.isclose(x["net"], 0.20 + 0.01 - 0.0015 * 1.8) and np.isclose(curve[-1], x["net"])
    assert np.isclose(x["worst"], 0.11)


def summary(res, trades):
    for tf in TFS:
        d, t = res[res.tf == tf], trades[trades.tf == tf]
        month = pd.to_datetime(t.entry_time, unit="s").dt.strftime("%Y-%m")
        g = (t.net - t.net.mean()).groupby(month).sum()
        k = len(g)
        tstat = t.net.mean() * len(t) / np.sqrt((g**2).sum() * k / (k - 1))
        e = t.gross - t.random
        ge = (e - e.mean()).groupby(month).sum()
        te = e.mean() * len(t) / np.sqrt((ge**2).sum() * k / (k - 1))
        print(f"\n== {tf}: {len(d)} coins, {len(t)} trades ({(~t.closed).sum()} still open at the end), "
              f"median {t.days.median():.0f} days held")
        print(f"per coin: mean {d.net.mean():+.1%}, median {d.net.median():+.1%}, made money {(d.net > 0).mean():.0%}"
              f" | closed trades only: mean {d.closed_net.mean():+.1%}, median {d.closed_net.median():+.1%}"
              f" | holding one short: mean {d.hold.mean():+.1%}, median {d.hold.median():+.1%}"
              f" | beat holding: {(d.net > d.hold).mean():.0%}")
        print(f"per trade: before costs {t.gross.mean():+.2%}, funding {t.funding.mean():+.2%}, net {t.net.mean():+.2%}"
              f" (t {tstat:+.1f}), median {t.net.median():+.2%}, wins {(t.net > 0).mean():.0%}")
        print(f"random start, same length: {t.random.mean():+.2%}; rule minus random {e.mean():+.2%} (t {te:+.1f})")
        print(f"rose against the short: 5%+ {(t.worst >= .05).mean():.0%}, 20%+ {(t.worst >= .2).mean():.0%}, "
              f"100%+ {(t.worst >= 1).mean():.1%}; largest {t.worst.max():.0%}")
        print(f"halves of each coin: mean {d.first_half.mean():+.1%} then {d.second_half.mean():+.1%}")


def main():
    self_check()
    source = "binance" if "binance" in sys.argv else "delta"
    if source == "delta":
        products = pd.read_csv(DELTA / "delta_crypto_data_1H_from_2024/_products.csv").set_index("symbol")
        tasks = [(source, s, p.contract_value) for s, p in products.iterrows()]
    else:
        names = sorted(p.name[: -len("_1h.csv")] for p in (BINANCE / "1hour").glob("*_1h.csv"))
        tasks = [(source, s, 1.0) for s in names if s not in LEFT_OUT]
    with ProcessPoolExecutor() as pool:
        done = list(pool.map(job, tasks))
    res = pd.DataFrame([r for d in done for r in d[0]])
    trades = pd.DataFrame([t for d in done for t in d[1]])
    OUT.mkdir(parents=True, exist_ok=True)
    trades.to_csv(OUT / f"{source}_trades.csv", index=False)
    print(source, len(tasks), "coins")
    summary(res, trades)
    if source == "delta":
        res["state"] = res.symbol.map(products.state)
        res["description"] = res.symbol.map(products.description)
    res.sort_values("net", ascending=False).to_csv(OUT / f"{source}_all_coins.csv", index=False)
    if source == "binance":
        return

    ok = res[(res.state == "live") & (res.trades >= MIN_TRADES) & (res.volume >= MIN_VOLUME)]
    best = ok.sort_values("net", ascending=False).drop_duplicates("symbol")
    print(f"\n{ok.symbol.nunique()} coins qualify for the ranking; by timeframe {ok.tf.value_counts().to_dict()}")
    top = best.head(15).copy()
    for tf in TFS:
        top[f"net_{tf}"] = top.symbol.map(res[res.tf == tf].set_index("symbol").net)
    top.to_csv(OUT / "top15.csv", index=False)
    pd.set_option("display.width", 250, "display.max_columns", 40, "display.max_colwidth", 40)
    print(top.drop(columns=["state"]).round(3).to_string(index=False))

    print("\nBest 15 of the first half, then the second half (one row per coin, same filters):")
    first = ok.sort_values("first_half", ascending=False).drop_duplicates("symbol").head(15)
    print(f"picked: {first.first_half.mean():+.1%} then {first.second_half.mean():+.1%}, median {first.second_half.median():+.1%}; "
          f"all qualifying rows: {ok.first_half.mean():+.1%} then {ok.second_half.mean():+.1%}, median {ok.second_half.median():+.1%}")
    print("rank correlation of the halves:", {tf: round(g.first_half.rank().corr(g.second_half.rank()), 2) for tf, g in ok.groupby("tf")})


if __name__ == "__main__":
    main()
