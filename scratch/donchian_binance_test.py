#!/usr/bin/env python3
"""Live Donchian rules, unchanged, on Binance 1h and 2h history. Plan fixed 2026-12-26 before any
hourly price was looked at.

RULE      DonchianChannelStrategy with config/settings.yaml as it is. Nothing may change after a result.
DATA      Every USDT perpetual Binance listed before 2025, delisted ones included, January 2020 to
          December 2024. Left out: index contracts and the USDC stablecoin. Hours without trades are
          dropped, and a coin with a hole of over a day is run as separate pieces.
          A position still open when the data ends (delisting included) is closed at the last price.
COSTS     0.05% fee + 0.10% slippage per side, as on Delta, plus the actual funding.
SIZE      Live sizing on a constant wallet: 1.5% risk over 2 x ATR, at most 7% margin at 5x. Results
          are % of wallet per trade.
MARKS     For each timeframe, over all coins:
          1. the average trade makes money after costs
          2. t >= 2.4, with trades grouped by entry month (coins move together, so trades in the
             same month are not independent)
          3. it makes money in both halves (split 1 July 2022)
          4. it still makes money without its three best coins
VERDICT   All four pass: the rules have a real edge on that timeframe. Otherwise not proven.
Everything printed under INFORMATION is not part of the verdict.

Run from the repo root (about 2 minutes; needs fetch_binance_history.py hourly and funding):
    venv/bin/python scratch/donchian_binance_test.py
"""

import logging
import os
import sys
import time
from concurrent.futures import ProcessPoolExecutor
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace

os.environ["TZ"] = "UTC"
time.tzset()
sys.path.insert(0, os.getcwd())

import numpy as np
import pandas as pd
import yaml

import core.config as cc

# settings.yaml only: get_config() would read .env and connect to Firestore
settings = yaml.safe_load(open("config/settings.yaml"))
cc._config = SimpleNamespace(
    settings=settings,
    backtesting=cc.BacktestingConfig(**settings["backtesting"]),
    risk_management=cc.RiskManagementConfig(**settings["risk_management"]),
)
from core.logger import setup_logging

setup_logging(log_level="ERROR")
logging.disable(logging.WARNING)

import core.trading as ct
from backtest.candle_transform import apply_heikin_ashi
from backtest.engine import map_ha_trades_to_raw_ohlc
from backtest.market_costs import MarketCosts
from backtest.portfolio_engine import SharedWalletPortfolioEngine
from strategies.donchian_strategy import DonchianChannelStrategy

ROOT = Path("../backtest-data/crypto-futures-binance")
LEFT_OUT = {"DEFIUSDT", "BTCDOMUSDT", "FOOTBALLUSDT", "BLUEBIRDUSDT", "USDCUSDT"}
SEC = {"1h": 3600, "2h": 7200}
SPLIT = datetime(2022, 7, 1).timestamp()
LEV, STOP = 5, 0.25
RM, BT = cc._config.risk_management, cc._config.backtesting
COST = 2 * (BT.commission + BT.slippage_base)


def seconds(text):
    return datetime.strptime(text.split(" (")[0], "%d-%m-%y %H:%M").timestamp()


def run_piece(raw, tf):
    strategy = DonchianChannelStrategy()
    strategy._suppress_persistence = True
    strategy.timeframe, strategy.leverage = tf, LEV
    strategy._update_bars_per_day(tf)
    strategy.run_backtest(apply_heikin_ashi(raw))
    if strategy.active_trade:
        last = {
            "exit_time": datetime.fromtimestamp(int(raw.time.iloc[-1])).strftime("%d-%m-%y %H:%M"),
            "exit_price": float(raw.close.iloc[-1]),
            "status": "CLOSED",
        }
        strategy.trades.append({**strategy.active_trade, **last})
    return map_ha_trades_to_raw_ohlc(strategy.trades, raw)


def job(task):
    symbol, tf = task
    raw = pd.read_csv(ROOT / f"{tf[0]}hour" / f"{symbol}_{tf}.csv")
    raw = raw[(raw.volume > 0) & (raw.low > 0)].reset_index(drop=True)
    trades = []
    for _, piece in raw.groupby((raw.time.diff() > 86400).cumsum()):
        if len(piece) > 110:  # the rules need 101 candles before the first signal
            trades += run_piece(piece.reset_index(drop=True), tf)

    path = ROOT / "funding-8h" / f"{symbol}_funding.csv"
    f = pd.read_csv(path) if path.exists() else pd.DataFrame({"time": [], "funding_rate": []})
    costs = MarketCosts(f.time.to_numpy(float), f.funding_rate.to_numpy(float))
    day = raw.quote_volume.groupby(raw.time // 86400).sum()
    legs = []
    for t in trades:
        entry, exit_, side = float(t["entry_price"]), float(t["exit_price"]), t["type"]
        # times are candle opens; fills happen at the candle's close
        t0, t1 = (seconds(t[k]) + SEC[tf] for k in ("entry_time", "exit_time"))
        part = 0.5 if t["status"] == "PARTIAL" or t.get("partial_exit") else 1.0
        size = min(
            RM.risk_pct_per_trade / (RM.atr_margin_multiplier * float(t["entry_atr"]) / entry),
            RM.fractional_margin_cap * LEV,
        )
        when = datetime.fromtimestamp
        legs.append(
            dict(
                symbol=symbol,
                tf=tf,
                t0=t0,
                side=side,
                status=t["status"],
                part=part,
                size=size * part,
                gross=(exit_ / entry - 1) * (1 if side == "LONG" else -1),
                funding=costs.funding_cost(side, 1.0, when(t0), when(t1)),
            )
        )
    batch = dict(symbol=symbol, timeframe=tf, leverage=LEV, enable_partial_tp=True)
    batch |= dict(stop_loss_pct=STOP, raw_trades=trades, market_costs=costs)
    return legs, batch, day


def stats(d, cost=COST):
    """Mean % of wallet per trade and its t, trades grouped by entry month."""
    pnl = 100 * d["size"] * (d.gross - cost - d.funding)
    n = d.part.sum()
    g = pd.DataFrame({"p": pnl, "n": d.part}).groupby(d.month).sum()
    mean = g.p.sum() / n
    resid = g.p - mean * g.n
    k = len(g)
    se = np.sqrt((resid**2).sum() * k / (k - 1)) / n
    return mean, mean / se, n


def show(name, d):
    mean, t, n = stats(d)
    w = d["size"].sum()
    gross, funding = (100 * (d["size"] * d[c]).sum() / w for c in ("gross", "funding"))
    print(
        f"{name:34s}{n:8.0f} trades {d.symbol.nunique():4d} coins | {mean:+.4f}% of wallet a trade,"
        f" t {t:+.2f} | of position: {gross:+.3f}% before costs, funding {funding:+.3f}%,"
        f" {gross - funding - 100 * COST:+.3f}% after"
    )
    return mean, t


def self_check():
    """The statistics on trades whose answer is known."""
    d = pd.DataFrame({"size": 0.5, "gross": [0.02, 0.04] * 6, "funding": 0.0, "part": 1.0})
    d["month"] = [i // 2 for i in range(12)]
    assert abs(stats(d, 0.01)[0] - 1.0) < 1e-9 and stats(d, 0.01)[1] > 1e6
    d["month"] = [i % 2 for i in range(12)]
    assert abs(stats(d, 0.01)[1] - 2.0) < 1e-9


def main():
    self_check()
    names = [p.name[: -len("_1h.csv")] for p in (ROOT / "1hour").glob("*_1h.csv")]
    tasks = [(s, tf) for s in names for tf in SEC if s not in LEFT_OUT]
    # longest files first, so no worker is left with a long job at the end
    tasks.sort(key=lambda x: -(ROOT / f"{x[1][0]}hour" / f"{x[0]}_{x[1]}.csv").stat().st_size)
    with ProcessPoolExecutor(10) as pool:
        done = list(pool.map(job, tasks))
    legs = pd.DataFrame([x for r in done for x in r[0]])
    legs["month"] = pd.to_datetime(legs.t0, unit="s").dt.strftime("%Y-%m")
    volume = pd.DataFrame({r[1]["symbol"]: r[2] for r in done if r[1]["timeframe"] == "1h"})
    volume = volume.sort_index().fillna(0)
    # average of the 30 days before each day; the day itself is not used
    rank = volume.rolling(30, min_periods=30).mean().shift(1).rank(axis=1, ascending=False)
    legs["rank"] = [rank.at[int(t // 86400), s] if t // 86400 in rank.index else np.nan
                    for t, s in zip(legs.t0, legs.symbol)]
    legs.to_pickle(Path(sys.argv[1]) if len(sys.argv) > 1 else "/tmp/donchian_binance_legs.pkl")

    for tf in SEC:
        d = legs[legs.tf == tf]
        print(f"\n===== {tf} =====")
        mean, t = show("all coins", d)
        h1 = show("to June 2022", d[d.t0 < SPLIT])[0]
        h2 = show("from July 2022", d[d.t0 >= SPLIT])[0]
        by_coin = (d["size"] * (d.gross - COST - d.funding)).groupby(d.symbol).sum()
        best = by_coin.nlargest(3).index
        rest = show("without best 3: " + " ".join(b[:-4] for b in best), d[~d.symbol.isin(best)])[0]
        marks = [mean > 0, t >= 2.4, h1 > 0 and h2 > 0, rest > 0]
        print("MARKS", marks, "->", "REAL EDGE" if all(marks) else "NOT PROVEN")
        print("INFORMATION")
        print(f"coins that made money: {100 * (by_coin > 0).mean():.0f}%")
        for side in ("LONG", "SHORT"):
            show(side.lower(), d[d.side == side])
        show("40 most traded coins", d[d["rank"] <= 40])
        show("the other coins", d[d["rank"] > 40])
        for year, g in d.groupby(d.month.str[:4]):
            show(year, g)

    print("\nINFORMATION: $1,000 on 1 January, ten most traded coins of the 90 days before, live rules")
    ct._METADATA_CACHE = {s: {"contract_value": 1e-7} for s in names}  # no rounding of sizes
    for tf in SEC:
        batches = {r[1]["symbol"]: r[1] for r in done if r[1]["timeframe"] == tf}
        for year in range(2020, 2025):
            start, end = (datetime(y, 1, 1).timestamp() for y in (year, year + 1))
            before = volume.loc[start // 86400 - 90 : start // 86400 - 1]
            if len(before) < 90:
                continue
            chosen = []
            for s in before.mean().nlargest(10).index:
                raw_trades = [
                    x for x in batches[s]["raw_trades"] if start <= seconds(x["entry_time"]) < end
                ]
                chosen.append({**batches[s], "raw_trades": raw_trades})
            r = SharedWalletPortfolioEngine(1000.0).run(chosen)
            print(f"{tf} {year}: {r['return_pct']:+7.1f}%  worst drop {r['max_dd_pct']:.0f}%"
                  f"  profit factor {r['profit_factor']:.2f}")


if __name__ == "__main__":
    main()
