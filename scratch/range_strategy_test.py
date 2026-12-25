"""Range trading (Bollinger re-entry in a quiet market), fixed rules, 40 liquid coins, offline.

Rules, written down before any result was seen (2026-12-25):
  market      ADX(14) below 20 on the signal candle, normal candles
  long        a candle closes below the lower band (20, 2 std), the next closes back inside
  short       a candle closes above the upper band, the next closes back inside
  target      the 20-candle average (from the last closed candle), touched inside a candle
  stop        1.5 x ATR(14) from the entry; if one candle touches both, the stop counts
  time limit  close of the 20th candle after entry

Passes only if: profit after costs in both halves, and weekly results do not move with Donchian.

Run: venv/bin/python scratch/range_strategy_test.py
"""

import sys
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

import double_dip_rsi_rule_comparison as lab  # shared data, costs and engine setup; patches get_config
import strategies.donchian_strategy as donchian_mod

assert donchian_mod.get_config() is lab.FAKE
donchian_mod.load_strategy_state = lambda *a, **k: None
donchian_mod.save_strategy_state = donchian_mod.clear_strategy_state = lambda *a, **k: None

BAND, WIDTH, PERIOD, ADX_MAX, STOP_ATR, MAX_BARS = 20, 2.0, 14, 20.0, 1.5, 20


def indicators(df):
    """Bands, Wilder ATR and ADX; every value uses only candles up to its own row."""
    d = df.copy()
    d["mid"] = d["close"].rolling(BAND).mean()
    dev = WIDTH * d["close"].rolling(BAND).std(ddof=0)
    d["lower"], d["upper"] = d["mid"] - dev, d["mid"] + dev
    prev = d["close"].shift()
    tr = pd.concat([d["high"] - d["low"], (d["high"] - prev).abs(), (d["low"] - prev).abs()], axis=1).max(axis=1)
    up, down = d["high"].diff(), -d["low"].diff()
    wilder = lambda x: x.ewm(alpha=1 / PERIOD, adjust=False, min_periods=PERIOD).mean()
    d["atr"] = wilder(tr)
    plus = wilder(up.where((up > down) & (up > 0), 0.0)) / d["atr"]
    minus = wilder(down.where((down > up) & (down > 0), 0.0)) / d["atr"]
    d["adx"] = wilder(100 * (plus - minus).abs() / (plus + minus))
    return d


class RangeStrategy:
    enable_partial_tp = False
    timeframe, leverage = "1h", 5

    def run_backtest(self, df):
        self.trades = []
        bars = indicators(df).to_dict("records")
        pos = None
        for i in range(1, len(bars)):
            last, bar = bars[i - 1], bars[i]
            stamp = datetime.fromtimestamp(bar["time"]).strftime("%d-%m-%y %H:%M")
            if pos:
                side, stop, target = pos["side"], pos["stop"], last["mid"]
                against, towards = (bar["low"], bar["high"]) if side == 1 else (bar["high"], bar["low"])
                fill = None
                if side * against <= side * stop:  # opening past the stop fills at the open
                    fill, why = (bar["open"] if side * bar["open"] <= side * stop else stop), "FIXED SL"
                elif side * towards >= side * target:
                    fill, why = (bar["open"] if side * bar["open"] >= side * target else target), "TARGET"
                elif i - pos["bar"] >= MAX_BARS:
                    fill, why = bar["close"], "TIME LIMIT"
                if fill is not None:
                    self.trades.append(dict(type="LONG" if side == 1 else "SHORT", entry_time=pos["time"],
                                            entry_price=pos["price"], entry_atr=pos["atr"], exit_time=stamp,
                                            exit_price=fill, status=why))
                    pos = None
            if pos is None and bar["adx"] < ADX_MAX:
                side = 0
                if last["close"] < last["lower"] and bar["lower"] <= bar["close"] < bar["mid"]:
                    side = 1
                elif last["close"] > last["upper"] and bar["mid"] < bar["close"] <= bar["upper"]:
                    side = -1
                if side:
                    pos = dict(side=side, price=bar["close"], atr=bar["atr"], bar=i, time=stamp,
                               stop=bar["close"] - side * STOP_ATR * bar["atr"])


def self_check():
    """Quiet market, a dip below the band and back, then each kind of exit."""
    closes = [100.0 + 0.5 * (-1) ** i for i in range(60)] + [98.0, 99.0]
    base = [dict(open=c, high=c + 0.6, low=c - 0.6, close=c) for c in closes]

    def play(*after):
        df = pd.DataFrame(base + [dict(zip(("open", "high", "low", "close"), b)) for b in after])
        df["time"] = 1_700_000_000 + 3600 * np.arange(len(df))
        s = RangeStrategy()
        s.run_backtest(df)
        return indicators(df), s.trades

    ind, trades = play((99.0, 101.0, 98.9, 100.5))
    assert [t["status"] for t in trades] == ["TARGET"] and trades[0]["type"] == "LONG"
    assert trades[0]["entry_price"] == 99.0 and np.isclose(trades[0]["exit_price"], ind["mid"].iloc[61])
    stop = 99.0 - STOP_ATR * ind["atr"].iloc[61]
    assert np.isclose(play((99.0, 101.0, 90.0, 100.5))[1][0]["exit_price"], stop)  # both touched: stop
    assert play((95.0, 95.5, 94.0, 95.0))[1][0]["exit_price"] == 95.0  # gap: open
    assert play(*[(99.0, 99.1, 98.9, 99.0)] * 25)[1][0]["status"] in ("TIME LIMIT", "TARGET")
    whole, cut = indicators(pd.DataFrame(base)), indicators(pd.DataFrame(base[:50]))
    assert np.allclose(whole.iloc[:50].fillna(0), cut.fillna(0))  # no look-ahead


def weekly(trades):
    if trades.empty:
        return pd.Series(dtype=float)
    when = pd.to_datetime(trades["Exit Time"], format="%d-%m-%y %H:%M")
    return trades.groupby(when.dt.to_period("W-SUN"))["Profit/Loss"].sum()


def run_coin(job):
    symbol, tf, kind = job
    first, start, mid, last = lab.periods()
    raw = lab.load(symbol, tf)
    if raw is None:
        return [], (kind, tf, symbol, pd.Series(dtype=float)), None
    costs = lab.costs_for(symbol, raw, first, last)
    if kind != "range":
        s = donchian_mod.DonchianChannelStrategy(symbol=symbol)
        s._update_bars_per_day(tf)
        t, _ = lab.trade(s, symbol, tf, raw, lab.apply_heikin_ashi(raw), costs, start, last)
        return [], (kind, tf, symbol, weekly(t)), None
    rows, full = [], None
    for free in (False, True):
        for period, a, b in (("full", start, last), ("H1", start, mid), ("H2", mid, last)):
            t, capital = lab.trade(RangeStrategy(), symbol, tf, raw, raw, costs, a, b, free=free)
            if period == "full" and not free:
                full = t
            rows.append(dict(symbol=symbol, tf=tf, period=period, costs=not free, **lab.summarise(t, capital)))
    return rows, (kind, tf, symbol, weekly(full)), full.assign(tf=tf)


def main():
    self_check()
    _, start, _, _ = lab.periods()
    basket = lab.pick_basket(start)
    live = [(c["symbol"], c["timeframe"]) for c in lab.SETTINGS["multi_coin"]["donchian_channel"]["symbols"]]
    jobs = [(s, tf, kind) for s in basket for tf in ("1h", "2h") for kind in ("range", "donchian")]
    jobs += [(s, tf, "live nine") for s, tf in live]
    with ProcessPoolExecutor(6) as pool:
        results = list(pool.map(run_coin, jobs))

    out = pd.DataFrame([row for rows, _, _ in results for row in rows])
    out.to_csv(Path(__file__).with_suffix(".csv"), index=False)
    trades = pd.concat([t for _, _, t in results if t is not None])
    trades.to_csv(Path(__file__).with_name("range_strategy_trades.csv"), index=False)
    pd.set_option("display.width", 220, "display.max_columns", 30)

    print(f"{len(basket)} coins\n\n== basket")
    g = out.groupby(["tf", "costs", "period"])
    print(pd.DataFrame(dict(avg=g["ret"].mean(), median=g["ret"].median(), in_profit=g["ret"].apply(lambda r: (r > 0).mean() * 100),
                            pf=g["win"].sum() / g["loss"].sum(), trades=g["trades"].sum(), longs=g["longs"].mean(),
                            shorts=g["shorts"].mean(), avg_dd=g["dd"].mean())).round(2).to_string())
    print("\n== BTC and ETH, after costs")
    d = out[out["symbol"].isin(["BTCUSD", "ETHUSD"]) & out["costs"]]
    print(d.pivot_table(index=["symbol", "tf"], columns="period", values="ret").round(2).to_string())

    print("\n== exits (after costs)")
    print(trades.groupby(["tf", "Exit Type"])["Profit/Loss"].agg(["count", "mean", "sum", lambda p: (p > 0).mean() * 100]).round(2).to_string())

    print("\n== weekly profit, correlation")
    books = {}
    for _, (kind, tf, _, week), _ in results:
        books.setdefault((kind, tf if kind != "live nine" else "live"), []).append(week)
    books = pd.DataFrame({k: pd.concat(v, axis=1).sum(axis=1) for k, v in books.items()}).fillna(0.0)
    print(books.corr().round(2).to_string(), f"\n{len(books)} weeks")
    print("\n== range result in Donchian's losing weeks (average per week, all coins)")
    for tf in ("1h", "2h"):
        for other in (("donchian", tf), ("live nine", "live")):
            bad = books[other] < 0
            print(tf, other, "losing weeks", int(bad.sum()), "range avg", round(books.loc[bad, ("range", tf)].mean(), 1),
                  "| other weeks", round(books.loc[~bad, ("range", tf)].mean(), 1))


if __name__ == "__main__":
    main()
