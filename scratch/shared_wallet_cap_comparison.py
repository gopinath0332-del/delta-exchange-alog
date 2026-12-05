#!/usr/bin/env python3
"""
Chronological Shared-Wallet Portfolio Backtest Comparison:
Uncapped 7% Dynamic Sizing vs. $1,000 Margin Cap per Trade.
"""

import os
import sys
import time
from datetime import datetime
from pathlib import Path

import numpy as np
import pandas as pd

# Ensure project root is on sys.path
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

os.environ["TZ"] = "UTC"
if hasattr(time, "tzset"):
    time.tzset()

from core.config import get_config
from core.trading import calculate_position_size, get_contract_value
from backtest.data_loader import DataLoader
from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy
from run_portfolio_backtest import load_portfolio_from_settings, find_csv


def parse_dt(ts_str: str) -> datetime:
    if isinstance(ts_str, datetime):
        return ts_str
    clean = str(ts_str).split(" (")[0].strip()
    return datetime.strptime(clean, "%d-%m-%y %H:%M")


def collect_raw_trades(data_root: str) -> tuple[list[dict], list[dict]]:
    """Run DonchianChannelStrategy on each portfolio coin and collect raw trade segments."""
    config = get_config()
    portfolio = load_portfolio_from_settings(config, "donchian_channel")
    now_ts = int(time.time())
    one_year_ago_ts = now_ts - (365 * 24 * 3600)

    all_segments = []
    for coin_cfg in portfolio:
        sym = coin_cfg["symbol"]
        tf = coin_cfg["timeframe"]
        leverage = coin_cfg.get("leverage", 5)
        internal_candle = "heikin_ashi" if "heikin" in coin_cfg.get("candle_type", "standard").lower() else "standard"

        filepath = find_csv(data_root, sym, tf)
        if filepath is None:
            print(f"[WARN] CSV not found for {sym}_{tf}")
            continue

        loader = DataLoader(str(filepath.parent))
        df = loader.load_data(filepath)
        df = df[df["time"] >= one_year_ago_ts].reset_index(drop=True)
        if df.empty:
            continue

        if internal_candle == "heikin_ashi":
            df = apply_heikin_ashi(df)

        strategy = DonchianChannelStrategy()
        strategy.timeframe = tf
        if hasattr(strategy, "_update_bars_per_day"):
            strategy._update_bars_per_day(tf)
        strategy.leverage = leverage
        strategy.run_backtest(df)
        raw_trades = getattr(strategy, "trades", [])

        # Assign stable _backtest_id per logical trade (matching BacktestEngine.run)
        next_id = 0
        partial_pending = {}
        for t in raw_trades:
            pair_key = f"{t.get('type', '')}_{t.get('entry_time', '')}"
            is_partial = t.get("status") == "PARTIAL" or "MILESTONE" in str(t.get("status", ""))
            if is_partial:
                if pair_key not in partial_pending:
                    t["_backtest_id"] = next_id
                    partial_pending[pair_key] = next_id
                    next_id += 1
                else:
                    t["_backtest_id"] = partial_pending[pair_key]
            elif pair_key in partial_pending:
                t["_backtest_id"] = partial_pending.pop(pair_key)
            else:
                t["_backtest_id"] = next_id
                next_id += 1

        # Filter valid closed/partial segments
        for t in raw_trades:
            if t["status"] not in ["CLOSED", "PARTIAL", "TRAIL STOP", "CHANNEL EXIT", "PNL EXIT"] and not (
                "exit_price" in t and t["exit_price"]
            ) and "MILESTONE" not in str(t.get("status", "")):
                continue
            entry_price = float(t["entry_price"])
            exit_price = float(t["exit_price"]) if t.get("exit_price") and t["exit_price"] != "-" else entry_price
            if exit_price == entry_price:
                continue

            all_segments.append({
                "symbol": sym,
                "timeframe": tf,
                "leverage": leverage,
                "enable_partial_tp": getattr(strategy, "enable_partial_tp", False),
                "stop_loss_pct": getattr(strategy, "stop_loss_pct", None),
                "trade_key": (sym, t["_backtest_id"]),
                "type": t["type"],
                "status": t.get("status", "CLOSED"),
                "entry_time": t["entry_time"],
                "exit_time": t["exit_time"],
                "dt_entry": parse_dt(t["entry_time"]),
                "dt_exit": parse_dt(t["exit_time"]),
                "entry_price": entry_price,
                "exit_price": exit_price,
                "entry_atr": float(t.get("entry_atr", 0.0) or 0.0),
                "exit_pct": float(t["exit_pct"]) if "exit_pct" in t else (0.5 if t["status"] == "PARTIAL" else 1.0),
            })

    return portfolio, all_segments


def simulate_shared_wallet(
    segments: list[dict],
    initial_wallet: float = 1000.0,
    max_margin_usd: float | None = None,
) -> dict:
    """
    Simulate chronological shared-wallet execution across all coins.
    At each trade's entry_time, size is computed from current shared_wallet.
    At each segment's exit_time, realized net_pnl is added to shared_wallet.
    """
    cfg = get_config()
    rm = cfg.risk_management
    commission = cfg.backtesting.commission
    risk_pct = getattr(rm, "risk_pct_per_trade", 0.015)
    frac_cap = getattr(rm, "fractional_margin_cap", 0.07)
    atr_mult = getattr(rm, "atr_margin_multiplier", 2.0)
    atr_cap_mult = getattr(rm, "atr_margin_cap_multiplier", 1.0)

    # Group segments by logical trade_key to create one ENTRY event per logical trade
    trades_by_key = {}
    for seg in segments:
        trades_by_key.setdefault(seg["trade_key"], []).append(seg)

    events = []
    for tkey, segs in trades_by_key.items():
        first = segs[0]
        events.append((first["dt_entry"], 0, "ENTRY", tkey, first))
        for seg in segs:
            events.append((seg["dt_exit"], 1, "EXIT", tkey, seg))

    # Sort chronologically; on ties process EXIT before ENTRY? Actually 1=EXIT, 0=ENTRY -> put EXIT=0, ENTRY=1 so closed capital is available
    events = []
    for tkey, segs in trades_by_key.items():
        first = segs[0]
        events.append((first["dt_entry"], 1, "ENTRY", tkey, first))
        for seg in segs:
            events.append((seg["dt_exit"], 0, "EXIT", tkey, seg))
    events.sort(key=lambda x: (x[0], x[1]))

    wallet = initial_wallet
    peak_wallet = initial_wallet
    max_dd_pct = 0.0
    first_20k_date = None

    initial_sizes = {}
    remaining_pct_map = {}
    capped_entries = 0
    total_entries = 0
    max_trade_margin_seen = 0.0

    closed_records = []

    for dt, _, ev_type, tkey, data in events:
        if ev_type == "ENTRY":
            sym = data["symbol"]
            cv = get_contract_value(sym)
            lev = data["leverage"]
            price = data["entry_price"]
            atr = data["entry_atr"]
            enable_ptp = data["enable_partial_tp"]

            if atr > 0:
                size, _ = calculate_position_size(
                    target_margin=0.0,
                    price=price,
                    leverage=lev,
                    contract_value=cv,
                    enable_partial_tp=enable_ptp,
                    sizing_method="fractional",
                    equity=wallet,
                    risk_pct=risk_pct,
                    atr=atr,
                    atr_multiplier=atr_mult,
                    fractional_margin_cap=frac_cap,
                    atr_margin_cap_multiplier=atr_cap_mult,
                )
            else:
                size = 2 if enable_ptp else 1

            actual_margin = (size * price * cv) / lev
            if max_margin_usd is not None and actual_margin > max_margin_usd:
                capped_entries += 1
                size = int((max_margin_usd * lev) / (price * cv))
                if enable_ptp:
                    if size % 2 != 0:
                        size -= 1
                    if size < 2:
                        size = 2
                else:
                    if size < 1:
                        size = 1
                actual_margin = (size * price * cv) / lev

            total_entries += 1
            if actual_margin > max_trade_margin_seen:
                max_trade_margin_seen = actual_margin

            initial_sizes[tkey] = size
            remaining_pct_map[tkey] = 1.0

        elif ev_type == "EXIT":
            sym = data["symbol"]
            cv = get_contract_value(sym)
            lev = data["leverage"]
            entry_price = data["entry_price"]
            exit_price = data["exit_price"]

            total_init_size = initial_sizes[tkey]
            cur_rem = remaining_pct_map.get(tkey, 1.0)
            exit_pct = data["exit_pct"]
            pos_size = total_init_size * cur_rem * exit_pct

            new_rem = cur_rem * (1.0 - exit_pct)
            if new_rem <= 0.0001:
                remaining_pct_map.pop(tkey, None)
            else:
                remaining_pct_map[tkey] = new_rem

            if data["type"] == "LONG":
                pnl = (exit_price - entry_price) * pos_size * cv
            else:
                pnl = (entry_price - exit_price) * pos_size * cv

            if data["stop_loss_pct"] is not None:
                seg_margin = (pos_size * entry_price * cv) / lev
                max_loss = seg_margin * data["stop_loss_pct"]
                if pnl < -max_loss:
                    pnl = -max_loss
                    price_diff = max_loss / (pos_size * cv)
                    exit_price = (entry_price - price_diff) if data["type"] == "LONG" else (entry_price + price_diff)

            comm = (entry_price * pos_size * cv * commission) + (exit_price * pos_size * cv * commission)
            net_pnl = pnl - comm
            wallet += net_pnl

            if wallet > peak_wallet:
                peak_wallet = wallet
            dd = (peak_wallet - wallet) / peak_wallet * 100.0 if peak_wallet > 0 else 0.0
            if dd > max_dd_pct:
                max_dd_pct = dd

            if first_20k_date is None and wallet >= 20000.0:
                first_20k_date = dt

            used_margin = (pos_size * entry_price * cv) / lev
            closed_records.append({
                "Symbol": sym,
                "Timeframe": data["timeframe"],
                "Margin": used_margin,
                "NetPnL": net_pnl,
                "WalletAfter": wallet,
            })

    df_res = pd.DataFrame(closed_records)
    wins = df_res[df_res["NetPnL"] > 0]["NetPnL"]
    losses = df_res[df_res["NetPnL"] < 0]["NetPnL"]
    gross_win = wins.sum()
    gross_loss = abs(losses.sum())
    pf = (gross_win / gross_loss) if gross_loss > 0 else float("inf")
    win_rate = (len(wins) / len(df_res) * 100.0) if len(df_res) > 0 else 0.0

    per_coin = []
    for sym, grp in df_res.groupby("Symbol"):
        c_wins = grp[grp["NetPnL"] > 0]["NetPnL"]
        c_losses = grp[grp["NetPnL"] < 0]["NetPnL"]
        c_pf = (c_wins.sum() / abs(c_losses.sum())) if len(c_losses) > 0 else float("inf")
        per_coin.append({
            "Symbol": sym,
            "TF": grp["Timeframe"].iloc[0],
            "Trades": len(grp),
            "WinRate": len(c_wins) / len(grp) * 100.0,
            "PF": c_pf,
            "NetPnL": grp["NetPnL"].sum(),
            "MaxSegMargin": grp["Margin"].max(),
        })
    per_coin.sort(key=lambda x: x["NetPnL"], reverse=True)

    return {
        "initial_wallet": initial_wallet,
        "final_wallet": wallet,
        "net_pnl": wallet - initial_wallet,
        "return_pct": (wallet - initial_wallet) / initial_wallet * 100.0,
        "peak_wallet": peak_wallet,
        "max_dd_pct": max_dd_pct,
        "total_segments": len(df_res),
        "total_entries": total_entries,
        "capped_entries": capped_entries,
        "win_rate": win_rate,
        "profit_factor": pf,
        "max_trade_margin_seen": max_trade_margin_seen,
        "first_20k_date": first_20k_date,
        "per_coin": per_coin,
    }


def main():
    data_root = r"D:\Workspace\crypto-backtest-data"
    print("Collecting raw strategy signals across 10 portfolio coins...")
    _, segments = collect_raw_trades(data_root)
    print(f"Collected {len(segments)} trade segments.\n")

    uncapped = simulate_shared_wallet(segments, initial_wallet=1000.0, max_margin_usd=None)
    capped = simulate_shared_wallet(segments, initial_wallet=1000.0, max_margin_usd=1000.0)

    print("=" * 95)
    print("SHARED WALLET COMPARISON ($1,000 Starting Wallet | 1.5% Risk | 7% Dynamic Margin Cap)")
    print("=" * 95)
    for label, res in [("Uncapped (7% of Shared Wallet)", uncapped), ("Capped ($1,000 Max Margin/Trade)", capped)]:
        print(f"\n--- {label} ---")
        print(f"  Final Wallet      : ${res['final_wallet']:,.2f}")
        print(f"  Net P&L           : +${res['net_pnl']:,.2f} ({res['return_pct']:+,.2f}%)")
        print(f"  Peak Wallet       : ${res['peak_wallet']:,.2f}")
        print(f"  Max Drawdown      : {res['max_dd_pct']:.2f}%")
        print(f"  Total Exits       : {res['total_segments']} (Entries: {res['total_entries']}, Capped: {res['capped_entries']})")
        print(f"  Win Rate / PF     : {res['win_rate']:.2f}% / {res['profit_factor']:.2f}")
        print(f"  Max Trade Margin  : ${res['max_trade_margin_seen']:,.2f}")
        print(f"  Reached $20,000   : {res['first_20k_date']}")

    print("\n" + "=" * 95)
    print(f"{'Symbol':<10} {'TF':<4} {'Trades':>6} {'Uncapped PnL':>16} {'Capped $1k PnL':>16} {'Diff':>14} {'Uncap MaxM':>11} {'Cap MaxM':>10}")
    print("-" * 95)
    cap_map = {c["Symbol"]: c for c in capped["per_coin"]}
    for u in uncapped["per_coin"]:
        c = cap_map[u["Symbol"]]
        diff = c["NetPnL"] - u["NetPnL"]
        print(
            f"{u['Symbol']:<10} {u['TF']:<4} {u['Trades']:>6} "
            f"${u['NetPnL']:>14,.2f} ${c['NetPnL']:>14,.2f} ${diff:>+12,.2f} "
            f"${u['MaxSegMargin']:>9,.2f} ${c['MaxSegMargin']:>8,.2f}"
        )


if __name__ == "__main__":
    main()
