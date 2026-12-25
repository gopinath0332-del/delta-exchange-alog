"""Double-Dip RSI with the current rules on every coin and timeframe, offline.

Run: venv/bin/python scratch/double_dip_rsi_all_coins.py [SYMBOL ...]
Results: scratch/double_dip_rsi_all_coins.csv (one row per coin, timeframe and period)
"""

import sys
import time
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import double_dip_rsi_rule_comparison as c

DAY = 86_400
OUT = Path(__file__).with_suffix(".csv")
MIN_BARS = 30  # fewer candles than this in a period: skipped


def daily(h):
    """Full UTC days built from 1-hour candles (no usable daily files exist)."""
    g = h.groupby(h["time"] // DAY)
    d = g.agg(open=("open", "first"), high=("high", "max"), low=("low", "min"), close=("close", "last"), volume=("volume", "sum"))
    d = d[g.size() == 24]
    d.insert(0, "time", d.index * DAY)
    return d.reset_index(drop=True)


def run_coin(job):
    symbol, (first, start, mid, last) = job
    hourly = c.load(symbol, "1h")
    usd = hourly["volume"] * hourly["close"] * c.get_contract_value(symbol)
    pre = hourly["time"] < start
    liquid = pre.sum() >= 85 * 24 and usd[pre].groupby(hourly["time"][pre] // DAY).sum().median() >= 100_000
    full_history = hourly["time"].iloc[0] <= first + 5 * DAY
    group = "liquid 40" if liquid else "other full history" if full_history else "listed later"
    begin = max(start, int(hourly["time"].iloc[0]) + 34 * DAY)  # 200 four-hour candles to warm up
    rows = []
    for tf in ("1h", "2h", "4h", "1d"):
        raw = daily(hourly) if tf == "1d" else c.load(symbol, tf)
        ha, costs = c.apply_heikin_ashi(raw), c.costs_for(symbol, raw, first, last)
        for period, a, b, free in (("full", begin, last, False), ("H1", begin, mid, False), ("H2", max(begin, mid), last, False), ("no costs", begin, last, True)):
            if ((raw["time"] >= a) & (raw["time"] < b)).sum() < MIN_BARS:
                continue
            s = c.dd_mod.DoubleDipRSIStrategy(symbol=symbol)
            s.entry_on_cross, s.require_prev_long_min_duration = True, False
            t, capital = c.trade(s, symbol, tf, raw, ha, costs, a, b, free=free)
            row = dict(symbol=symbol, tf=tf, period=period, group=group, days=(b - a) / DAY, **c.summarise(t, capital))
            if len(t):
                per_trade = t.groupby("Entry Time")["Profit/Loss"].sum()
                row.update(best=per_trade.max() / capital * 100, notional=(t["Margin"] * 5).sum())
            rows.append(row)
    return rows


def report(out):
    pd.set_option("display.width", 200, "display.max_columns", 30)
    out = out.copy()
    out["pnl"] = out["win"] - out["loss"]
    traded = out[out["trades"] > 0]
    print("coins without a trade:", out[(out["period"] == "full") & (out["trades"] == 0)].groupby(["tf", "group"]).size().to_dict())

    def table(d, by):
        g = d.groupby(by)
        return pd.DataFrame(dict(
            coins=g.size(), avg=g["ret"].mean(), median=g["ret"].median(), in_profit=g["ret"].apply(lambda r: (r > 0).mean() * 100),
            pf=g["win"].sum() / g["loss"].sum(), pnl_per_100_traded=g["pnl"].sum() / g["notional"].sum() * 100, trades=g["trades"].sum(),
            avg_dd=g["dd"].mean(), avg_without_best=(d["ret"] - d["best"]).groupby([d[k] for k in by]).mean())).round(2).to_string()

    print("\n== all coins\n", table(traded, ["tf", "period"]))
    print("\n== by group\n", table(traded[traded["period"].isin(["full", "no costs"])], ["tf", "period", "group"]))
    print("\n== do first-half winners keep winning? (coins with 5+ trades in both halves)")
    h = traded[traded["trades"] >= 5].pivot_table(index=["tf", "symbol"], columns="period", values="ret")[["H1", "H2"]].dropna()
    for tf, d in h.groupby(level=0):
        win, top = d[d["H1"] > 0], d.nlargest(20, "H1")
        print(f"{tf}: {len(d)} coins, H2 avg {d['H2'].mean():.1f}% | {len(win)} H1 winners -> H2 avg {win['H2'].mean():.1f}%, "
              f"{(win['H2'] > 0).mean() * 100:.0f}% win again (all: {(d['H2'] > 0).mean() * 100:.0f}%) | top 20 -> {top['H2'].mean():.1f}% "
              f"| rank corr {d['H1'].rank().corr(d['H2'].rank()):.2f}")
    full = traded[traded["period"] == "full"].set_index(["tf", "symbol"])
    full = full.join(traded.pivot_table(index=["tf", "symbol"], columns="period", values="ret")[["H1", "H2"]])
    for tf in ("1h", "2h", "4h", "1d"):
        print(f"\n== best 8, {tf}\n", full.loc[tf].nlargest(8, "ret")[["group", "days", "ret", "best", "H1", "H2", "dd", "trades"]].round(1).to_string())
    both = traded[traded["trades"] >= 5].pivot_table(index="symbol", columns=["tf", "period"], values="ret")
    ok = [s for s in both.index if all(both.loc[s].get((tf, p), np.nan) > 0 for tf in ("1h", "2h", "4h") for p in ("H1", "H2"))]
    print("\nprofitable in both halves on 1h, 2h and 4h:", ok)


def main():
    began = time.time()
    span = c.periods()
    symbols = sys.argv[1:] or [p.stem[:-3] for p in sorted((c.DATA / "delta_crypto_data_1H").glob("*_1h.csv"))]
    with ProcessPoolExecutor(8) as pool:
        out = pd.DataFrame([r for part in pool.map(run_coin, [(s, span) for s in symbols]) for r in part])
    if not sys.argv[1:]:
        out.to_csv(OUT, index=False)
    print(f"{len(symbols)} coins in {time.time() - began:.0f}s")

    # Same rules, coins and dates as the saved comparison must give the same numbers
    old = pd.read_csv(Path(c.__file__).with_suffix(".csv"))
    old = old[(old["rule"] == "crosses 70") & ~old["short_filter"]]
    m = out.merge(old, on=["symbol", "tf", "period"], suffixes=("", "_old"))
    print(f"check against saved comparison: {len(m)} rows, largest difference {(m['ret'] - m['ret_old']).abs().max():.6f} points")
    assert len(m) and np.allclose(m["ret"], m["ret_old"])
    report(out)


if __name__ == "__main__":
    main()
