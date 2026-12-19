#!/usr/bin/env python3
r"""
Walk-Forward & Slippage Stress Testing for multi_coin.donchian_channel.

Runs:
1. Walk-Forward Regime Splits (First 6M vs Last 6M, plus 4x 3-month quarters)
   using full-history indicator warmup and SharedWalletPortfolioEngine.
2. Slippage Sensitivity Sweep (1x, 2x, 3x, 4x base + market-impact slippage).

Usage:
    .\venv\Scripts\python.exe run_stress_test.py
"""

import argparse
import copy
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

os.environ["TZ"] = "UTC"
if hasattr(time, "tzset"):
    time.tzset()

from core.config import get_config
from core.logger import setup_logging
from backtest.data_loader import DataLoader
from backtest.candle_transform import apply_heikin_ashi
from backtest.engine import map_ha_trades_to_raw_ohlc
from backtest.portfolio_engine import SharedWalletPortfolioEngine
from strategies.donchian_strategy import DonchianChannelStrategy
from run_portfolio_backtest import load_portfolio_from_settings, find_csv


def _parse_dt_utc(ts_str: str) -> datetime:
    clean = str(ts_str).split(" (")[0].strip()
    return datetime.strptime(clean, "%d-%m-%y %H:%M").replace(tzinfo=timezone.utc)


def collect_portfolio_batches(data_root: str) -> tuple[list[dict], datetime, datetime]:
    """Load 1-year data per coin, run DonchianChannelStrategy on HA, map fills to raw OHLC."""
    config = get_config()
    portfolio = load_portfolio_from_settings(config, "donchian_channel")
    now_ts = int(time.time())
    one_year_ago_ts = now_ts - (365 * 24 * 3600)

    batches = []
    min_dt = None
    max_dt = None

    for coin_cfg in portfolio:
        sym = coin_cfg["symbol"]
        tf = coin_cfg["timeframe"]
        leverage = coin_cfg.get("leverage", 5)
        internal_candle = "heikin_ashi" if "heikin" in coin_cfg.get("candle_type", "standard").lower() else "standard"

        filepath = find_csv(data_root, sym, tf)
        if filepath is None:
            continue

        loader = DataLoader(str(filepath.parent))
        df = loader.load_data(filepath)
        df = df[df["time"] >= one_year_ago_ts].reset_index(drop=True)
        if df.empty:
            continue

        t0 = datetime.fromtimestamp(float(df["time"].iloc[0]), tz=timezone.utc)
        t1 = datetime.fromtimestamp(float(df["time"].iloc[-1]), tz=timezone.utc)
        min_dt = t0 if min_dt is None or t0 < min_dt else min_dt
        max_dt = t1 if max_dt is None or t1 > max_dt else max_dt

        raw_df = df.copy()
        sig_df = apply_heikin_ashi(df) if internal_candle == "heikin_ashi" else df

        strategy = DonchianChannelStrategy()
        strategy.timeframe = tf
        if hasattr(strategy, "_update_bars_per_day"):
            strategy._update_bars_per_day(tf)
        strategy.leverage = leverage
        strategy.run_backtest(sig_df)
        raw_trades = getattr(strategy, "trades", [])

        if internal_candle == "heikin_ashi":
            map_ha_trades_to_raw_ohlc(raw_trades, raw_df)

        strat_cfg = config.settings.get("strategies", {}).get("donchian_channel", {})
        batches.append({
            "symbol": sym,
            "timeframe": tf,
            "leverage": leverage,
            "enable_partial_tp": getattr(strategy, "enable_partial_tp", False),
            "stop_loss_pct": strat_cfg.get("stop_loss_pct", None),
            "raw_trades": raw_trades,
        })

    return batches, min_dt, max_dt


def filter_batches_by_window(batches: list[dict], start_dt: datetime, end_dt: datetime) -> list[dict]:
    """Keep trades whose entry_time falls within [start_dt, end_dt)."""
    filtered = []
    for b in batches:
        kept = []
        for t in b["raw_trades"]:
            try:
                e_dt = _parse_dt_utc(t["entry_time"])
            except Exception:
                continue
            if start_dt <= e_dt < end_dt:
                kept.append(copy.copy(t))
        filtered.append({**b, "raw_trades": kept})
    return filtered


def run_walk_forward(batches: list[dict], min_dt: datetime, max_dt: datetime, capital: float) -> None:
    total_sec = (max_dt - min_dt).total_seconds()
    half_dt = datetime.fromtimestamp(min_dt.timestamp() + total_sec * 0.5, tz=timezone.utc)

    windows = [
        ("In-Sample (First 6M)", min_dt, half_dt),
        ("Out-of-Sample (Last 6M)", half_dt, max_dt),
    ]
    for q in range(4):
        q_start = datetime.fromtimestamp(min_dt.timestamp() + total_sec * (q / 4.0), tz=timezone.utc)
        q_end = datetime.fromtimestamp(min_dt.timestamp() + total_sec * ((q + 1) / 4.0), tz=timezone.utc)
        windows.append((f"Quarter {q + 1} (3M)", q_start, q_end))

    print("\n" + "=" * 110)
    print(f"  {'WALK-FORWARD & REGIME SPLIT ANALYSIS ($1,000 Shared Wallet | Real OHLC | 1x Slippage | $1k Cap)':^106}")
    print("=" * 110)
    print(f"  {'Window':<25} {'Period (UTC)':<25} {'Final':>11} {'Return':>10} {'MaxDD':>8} {'Entries':>8} {'Win%':>7} {'PF':>6}")
    print("-" * 110)

    for label, w_start, w_end in windows:
        w_batches = filter_batches_by_window(batches, w_start, w_end)
        res = SharedWalletPortfolioEngine(initial_wallet=capital).run(w_batches)
        period_str = f"{w_start.strftime('%Y-%m-%d')} -> {w_end.strftime('%Y-%m-%d')}"
        pf_str = f"{res['profit_factor']:.2f}" if res["profit_factor"] != float("inf") else "inf"
        print(
            f"  {label:<25} {period_str:<25} "
            f"${res['final_wallet']:>9,.2f} {res['return_pct']:>+9.2f}% "
            f"{res['max_dd_pct']:>7.2f}% {res['total_entries']:>8} "
            f"{res['win_rate']:>6.1f}% {pf_str:>6}"
        )
    print("=" * 110)


def run_slippage_sweep(batches: list[dict], capital: float) -> None:
    cfg = get_config()
    orig_base = cfg.backtesting.slippage_base
    orig_impact = cfg.backtesting.slippage_impact_rate

    print("\n" + "=" * 110)
    print(f"  {'SLIPPAGE SENSITIVITY SWEEP (Full 1-Year Shared Wallet | Real OHLC | $1k Margin Cap)':^106}")
    print("=" * 110)
    print(f"  {'Multiplier':<18} {'Base Slip':>10} {'Impact Rate':>12} {'Final Wallet':>14} {'Return':>12} {'MaxDD':>8} {'Win%':>7} {'PF':>6}")
    print("-" * 110)

    try:
        for mult in [0.0, 1.0, 2.0, 3.0, 4.0]:
            cfg.backtesting.slippage_base = orig_base * mult
            cfg.backtesting.slippage_impact_rate = orig_impact * mult
            b_copy = [{**b, "raw_trades": [copy.copy(t) for t in b["raw_trades"]]} for b in batches]
            res = SharedWalletPortfolioEngine(initial_wallet=capital).run(b_copy)
            label = f"{mult:.0f}x Slippage" + (" (Baseline)" if mult == 1.0 else " (Zero Slip)" if mult == 0.0 else "")
            pf_str = f"{res['profit_factor']:.2f}" if res["profit_factor"] != float("inf") else "inf"
            print(
                f"  {label:<18} {cfg.backtesting.slippage_base*100:>9.2f}% "
                f"{cfg.backtesting.slippage_impact_rate*100:>11.2f}% "
                f"${res['final_wallet']:>12,.2f} {res['return_pct']:>+11.2f}% "
                f"{res['max_dd_pct']:>7.2f}% {res['win_rate']:>6.1f}% {pf_str:>6}"
            )
    finally:
        cfg.backtesting.slippage_base = orig_base
        cfg.backtesting.slippage_impact_rate = orig_impact

    print("=" * 110 + "\n")


def main():
    parser = argparse.ArgumentParser(description="Walk-Forward & Slippage Stress Tests")
    parser.add_argument("--data-folder", type=str, default=os.environ.get("BACKTEST_DATA_ROOT", str(Path(__file__).resolve().parent.parent / "backtest-data" / "crypto-futures")))
    parser.add_argument("--capital", type=float, default=1000.0)
    args = parser.parse_args()

    setup_logging(log_level="WARNING")
    print("Loading 1-year portfolio data and generating strategy signals...")
    batches, min_dt, max_dt = collect_portfolio_batches(args.data_folder)
    if not batches:
        print("No data found. Exiting.")
        sys.exit(1)

    run_walk_forward(batches, min_dt, max_dt, args.capital)
    run_slippage_sweep(batches, args.capital)


if __name__ == "__main__":
    main()
