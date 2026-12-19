#!/usr/bin/env python3
"""
Compare Baseline Donchian Strategy vs Profit-Retracement Partial Exit.

Idea:
  If a trade has NOT triggered the ATR Partial TP (6.0 * ATR), and its unrealized
  margin PnL reaches at least `min_peak_pct` (e.g., 30%, 50%, 70%), and then
  retraces by 50% from that peak (e.g., 70% -> 35%), take a 50% partial exit
  and keep the remaining 50% position open for trailing SL / channel exit.

Tests both:
  - Per-coin isolated backtest (BacktestEngine)
  - Chronological Shared-Wallet Portfolio simulation (SharedWalletPortfolioEngine)
"""

import logging
import os
import sys
import time
from pathlib import Path
from typing import Any, Dict, List

import numpy as np
import pandas as pd

os.environ["TZ"] = "UTC"
if hasattr(time, "tzset"):
    time.tzset()

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from backtest.candle_transform import apply_heikin_ashi
from backtest.data_loader import DataLoader
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_metrics
from backtest.portfolio_engine import SharedWalletPortfolioEngine
from core.config import get_config
from run_portfolio_backtest import find_csv, load_portfolio_from_settings
from strategies.donchian_strategy import DonchianChannelStrategy

from core.logger import setup_logging
setup_logging(log_level="WARNING")
logging.disable(logging.INFO)


class RetracePartialDonchianStrategy(DonchianChannelStrategy):
    """DonchianChannelStrategy with optional profit-retracement partial exit."""

    def __init__(
        self,
        enable_retrace_partial: bool = False,
        min_peak_pct: float = 50.0,
        giveback_pct: float = 0.50,
        retrace_mode: str = "intraday",  # "intraday" or "close"
    ):
        super().__init__()
        self.enable_retrace_partial = enable_retrace_partial
        self.min_peak_pct = min_peak_pct
        self.giveback_pct = giveback_pct
        self.retrace_mode = retrace_mode
        self._raw_entry_price: float | None = None
        self._max_profit_pct: float = 0.0
        self.retrace_partials_triggered: int = 0

    def run_backtest(self, df: pd.DataFrame):
        previous_suppression = self._suppress_persistence
        self._suppress_persistence = True
        self.trades = []
        self.current_position = 0
        self.active_trade = None
        self.entry_price = None
        self.tp_level = None
        self.trailing_stop_level = None
        self.initial_sl_price = None
        self.last_long_duration_bars = 0
        self.long_entry_bar = None
        self._raw_entry_price = None
        self._max_profit_pct = 0.0
        self.retrace_partials_triggered = 0
        self.reset_milestones()

        if df.empty:
            self._suppress_persistence = previous_suppression
            return

        upper_channel = df["high"].rolling(window=self.enter_period).max()
        lower_channel = df["low"].rolling(window=self.exit_period).min()

        high_low = df["high"] - df["low"]
        high_close = np.abs(df["high"] - df["close"].shift())
        low_close = np.abs(df["low"] - df["close"].shift())
        true_range = pd.concat([high_low, high_close, low_close], axis=1).max(axis=1)
        atr_series = true_range.ewm(span=self.atr_period, adjust=False).mean()

        ema_src = df[self.ema_source] if self.ema_source in df.columns else df["close"]
        ema_series = ema_src.ewm(span=self.ema_length, adjust=False).mean()

        has_raw = "raw_high" in df.columns and "raw_low" in df.columns and "raw_open" in df.columns

        for i in range(len(df)):
            if i < max(self.enter_period, self.exit_period, self.atr_period, self.ema_length) + 1:
                continue

            current_time_ms = df["time"].iloc[i] * 1000
            close = df["close"].iloc[i]
            raw_close = float(df["raw_close"].iloc[i]) if "raw_close" in df.columns else float(close)
            raw_open = float(df["raw_open"].iloc[i]) if has_raw else float(df["open"].iloc[i])
            raw_high = float(df["raw_high"].iloc[i]) if has_raw else float(df["high"].iloc[i])
            raw_low = float(df["raw_low"].iloc[i]) if has_raw else float(df["low"].iloc[i])
            high = df["high"].iloc[i]
            low = df["low"].iloc[i]
            upper = upper_channel.iloc[i]
            lower = lower_channel.iloc[i]
            atr = atr_series.iloc[i]
            ema = ema_series.iloc[i]

            if pd.isna(upper) or pd.isna(lower):
                continue

            indicators = {"upper": upper, "lower": lower, "atr": atr}

            # 1. Update Trailing Stop
            if self.trailing_stop_level is not None:
                if self.current_position == 1:
                    new_stop = close - (atr * self.atr_mult_trail)
                    if new_stop > self.trailing_stop_level:
                        self.trailing_stop_level = new_stop
                elif self.current_position == -1:
                    new_stop = close + (atr * self.atr_mult_trail)
                    if new_stop < self.trailing_stop_level:
                        self.trailing_stop_level = new_stop

            # Fixed Stop Loss Hit (Intra-candle)
            if self.initial_sl_price is not None:
                if self.current_position == 1 and low <= self.initial_sl_price:
                    self.update_position_state("EXIT_LONG", current_time_ms, indicators, self.initial_sl_price, "Fixed SL Hit")
                    if self.long_entry_bar is not None:
                        self.last_long_duration_bars = i - self.long_entry_bar
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0
                    continue
                elif self.current_position == -1 and high >= self.initial_sl_price:
                    self.update_position_state("EXIT_SHORT", current_time_ms, indicators, self.initial_sl_price, "Fixed SL Hit")
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0
                    continue

            # Trailing Stop Hit (Candle-Close)
            if self.trailing_stop_level is not None:
                trail_check_price = raw_close if self.trail_stop_on_raw_close else close
                if self.current_position == 1 and trail_check_price <= self.trailing_stop_level:
                    self.update_position_state("EXIT_LONG", current_time_ms, indicators, trail_check_price, "Trailing SL Hit")
                    if self.long_entry_bar is not None:
                        self.last_long_duration_bars = i - self.long_entry_bar
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0
                    continue
                elif self.current_position == -1 and trail_check_price >= self.trailing_stop_level:
                    self.update_position_state("EXIT_SHORT", current_time_ms, indicators, trail_check_price, "Trailing SL Hit")
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0
                    continue

            # Partial TP Check (6.0 * ATR)
            if self.enable_partial_tp and not self.partial_exit_done and self.tp_level is not None:
                if self.current_position == 1 and high >= self.tp_level:
                    self.update_position_state("PARTIAL_EXIT", current_time_ms, indicators, self.tp_level, f"Partial TP Hit: {self.tp_level:.4f}")
                elif self.current_position == -1 and low <= self.tp_level:
                    self.update_position_state("PARTIAL_EXIT", current_time_ms, indicators, self.tp_level, f"Partial TP Hit: {self.tp_level:.4f}")

            # Profit-Retracement Partial Exit (only if no partial TP has triggered yet)
            if (
                self.enable_retrace_partial
                and self.current_position != 0
                and not self.partial_exit_done
                and self._raw_entry_price
                and self._raw_entry_price > 0
            ):
                if self.retrace_mode == "intraday":
                    # Check against prior bars' peak first (avoids intra-bar ordering ambiguity)
                    if self._max_profit_pct >= self.min_peak_pct:
                        trigger_pnl_pct = self._max_profit_pct * (1.0 - self.giveback_pct)
                        if self.current_position == 1:
                            trig_price = self._raw_entry_price * (1.0 + trigger_pnl_pct / (100.0 * self.leverage))
                            if raw_low <= trig_price:
                                fill_price = min(raw_open, trig_price)
                                self.retrace_partials_triggered += 1
                                self.update_position_state(
                                    "PARTIAL_EXIT",
                                    current_time_ms,
                                    indicators,
                                    fill_price,
                                    f"Retrace Partial: peak {self._max_profit_pct:.1f}% -> {trigger_pnl_pct:.1f}%",
                                )
                        else:
                            trig_price = self._raw_entry_price * (1.0 - trigger_pnl_pct / (100.0 * self.leverage))
                            if raw_high >= trig_price:
                                fill_price = max(raw_open, trig_price)
                                self.retrace_partials_triggered += 1
                                self.update_position_state(
                                    "PARTIAL_EXIT",
                                    current_time_ms,
                                    indicators,
                                    fill_price,
                                    f"Retrace Partial: peak {self._max_profit_pct:.1f}% -> {trigger_pnl_pct:.1f}%",
                                )

                    # Update peak profit from current bar's favorable extreme
                    if not self.partial_exit_done:
                        if self.current_position == 1:
                            bar_peak = (raw_high - self._raw_entry_price) / self._raw_entry_price * self.leverage * 100.0
                        else:
                            bar_peak = (self._raw_entry_price - raw_low) / self._raw_entry_price * self.leverage * 100.0
                        if bar_peak > self._max_profit_pct:
                            self._max_profit_pct = bar_peak

                else:  # "close" mode
                    if self.current_position == 1:
                        bar_peak = (raw_high - self._raw_entry_price) / self._raw_entry_price * self.leverage * 100.0
                        close_pnl = (raw_close - self._raw_entry_price) / self._raw_entry_price * self.leverage * 100.0
                    else:
                        bar_peak = (self._raw_entry_price - raw_low) / self._raw_entry_price * self.leverage * 100.0
                        close_pnl = (self._raw_entry_price - raw_close) / self._raw_entry_price * self.leverage * 100.0
                    if bar_peak > self._max_profit_pct:
                        self._max_profit_pct = bar_peak

                    if self._max_profit_pct >= self.min_peak_pct:
                        trigger_pnl_pct = self._max_profit_pct * (1.0 - self.giveback_pct)
                        if close_pnl <= trigger_pnl_pct:
                            self.retrace_partials_triggered += 1
                            self.update_position_state(
                                "PARTIAL_EXIT",
                                current_time_ms,
                                indicators,
                                raw_close,
                                f"Retrace Partial (Close): peak {self._max_profit_pct:.1f}% -> {close_pnl:.1f}%",
                            )

            upper_prev = upper_channel.iloc[i - 1]
            lower_prev = lower_channel.iloc[i - 1]

            if self.current_position == 0:
                if self.allow_long and close >= upper_prev and close > ema:
                    self.update_position_state("ENTRY_LONG", current_time_ms, indicators, close, "Breakout + EMA")
                    self.entry_price = close
                    self.tp_level = close + (atr * self.atr_mult_tp)
                    self.trailing_stop_level = close - (atr * self.atr_mult_trail)
                    self.long_entry_bar = i
                    self.partial_exit_done = False
                    self._raw_entry_price = raw_close
                    self._max_profit_pct = 0.0
                    self.reset_milestones()
                elif self.allow_short and close <= lower_prev and close < ema:
                    if self.min_long_days == 0 or (self.last_long_duration_bars >= self.min_long_bars):
                        self.update_position_state("ENTRY_SHORT", current_time_ms, indicators, close, "Breakdown + EMA")
                        self.entry_price = close
                        self.tp_level = close - (atr * self.atr_mult_tp)
                        self.trailing_stop_level = close + (atr * self.atr_mult_trail)
                        self.partial_exit_done = False
                        self._raw_entry_price = raw_close
                        self._max_profit_pct = 0.0
                        self.reset_milestones()

            elif self.current_position == 1:
                if close <= lower_prev:
                    self.update_position_state("EXIT_LONG", current_time_ms, indicators, close, "Breakdown")
                    if self.long_entry_bar is not None:
                        self.last_long_duration_bars = i - self.long_entry_bar
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0

            elif self.current_position == -1:
                if close >= upper_prev:
                    self.update_position_state("EXIT_SHORT", current_time_ms, indicators, close, "Breakout")
                    self._raw_entry_price = None
                    self._max_profit_pct = 0.0

        self._suppress_persistence = previous_suppression


def load_portfolio_data(data_root: str = "../backtest-data/crypto-futures-snapshot-2026-12-11") -> List[Dict[str, Any]]:
    cfg = get_config()
    portfolio = load_portfolio_from_settings(cfg, "donchian_channel")
    now_ts = int(time.time())
    one_year_ago = now_ts - 365 * 86400

    loaded = []
    for coin in portfolio:
        sym, tf, lev = coin["symbol"], coin["timeframe"], coin["leverage"]
        fp = find_csv(data_root, sym, tf)
        df = DataLoader(str(fp.parent)).load_data(fp)
        df = df[df["time"] >= one_year_ago].reset_index(drop=True)
        raw_df = df.copy()
        ha_df = apply_heikin_ashi(df)
        ha_df["raw_open"] = raw_df["open"].values
        ha_df["raw_high"] = raw_df["high"].values
        ha_df["raw_low"] = raw_df["low"].values
        ha_df["raw_close"] = raw_df["close"].values
        loaded.append({"symbol": sym, "timeframe": tf, "leverage": lev, "ha_df": ha_df, "raw_df": raw_df})
    return loaded


def run_scenario(
    data: List[Dict[str, Any]],
    label: str,
    enable_retrace: bool,
    min_peak_pct: float = 50.0,
    giveback_pct: float = 0.50,
    retrace_mode: str = "intraday",
) -> Dict[str, Any]:
    coin_batches = []
    per_coin_results = []
    total_retrace_triggers = 0

    for item in data:
        sym, tf, lev = item["symbol"], item["timeframe"], item["leverage"]
        strat = RetracePartialDonchianStrategy(
            enable_retrace_partial=enable_retrace,
            min_peak_pct=min_peak_pct,
            giveback_pct=giveback_pct,
            retrace_mode=retrace_mode,
        )
        strat._update_bars_per_day(tf)
        strat.leverage = lev

        eng = BacktestEngine(strat, sym, tf, "donchian_channel", leverage=lev)
        trades, eq_df = eng.run(item["ha_df"], raw_df=item["raw_df"])
        m = calculate_metrics(
            strategy_name=f"donchian_channel ({sym})",
            initial_capital=1000.0,
            final_capital=eng.equity,
            trades=trades,
            equity_df=eq_df,
            data_df=item["raw_df"],
        )
        total_retrace_triggers += strat.retrace_partials_triggered

        per_coin_results.append({
            "symbol": sym,
            "tf": tf,
            "return_pct": m.get("Total Return %", 0.0),
            "net_pnl": eng.equity - 1000.0,
            "pf": m.get("Profit Factor", 0.0),
            "win_rate": m.get("Win Rate %", 0.0),
            "max_dd": m.get("Max Drawdown %", 0.0),
            "sharpe": m.get("Sharpe Ratio", 0.0),
            "trades": m.get("Number of Trades", 0),
            "retrace_hits": strat.retrace_partials_triggered,
        })

        coin_batches.append({
            "symbol": sym,
            "timeframe": tf,
            "leverage": lev,
            "enable_partial_tp": strat.enable_partial_tp,
            "stop_loss_pct": strat.stop_loss_pct,
            "raw_trades": list(strat.trades),
        })

    sw = SharedWalletPortfolioEngine(initial_wallet=1000.0, sizing_method="fractional")
    sw_res = sw.run(coin_batches)
    iso_net_pnl = sum(r["net_pnl"] for r in per_coin_results)

    return {
        "label": label,
        "sw_final": sw_res["final_wallet"],
        "sw_return_pct": sw_res["return_pct"],
        "sw_max_dd": sw_res["max_dd_pct"],
        "sw_win_rate": sw_res["win_rate"],
        "sw_pf": sw_res["profit_factor"],
        "iso_return_pct": (iso_net_pnl / 1000.0) * 100.0,
        "retrace_hits": total_retrace_triggers,
        "per_coin": per_coin_results,
    }


def main():
    data = load_portfolio_data()
    scenarios = [
        ("Baseline (ATR 6x Partial TP only)", False, 0.0, 0.50, "intraday"),
    ]
    for mode in ["intraday", "close"]:
        for peak in [20.0, 30.0, 40.0, 50.0, 60.0, 70.0]:
            scenarios.append((f"Retrace 50% | Peak>={peak:.0f}% | {mode}", True, peak, 0.50, mode))

    results = []
    for label, en, peak, gb, mode in scenarios:
        res = run_scenario(data, label, en, peak, gb, mode)
        results.append(res)

    print("\n" + "=" * 116)
    print(f"{'Scenario':<42} | {'SW Wallet':>10} | {'SW Ret%':>9} | {'SW DD%':>7} | {'SW WR%':>7} | {'SW PF':>6} | {'IsoRet%':>8} | {'Hits':>5}")
    print("-" * 116)
    for r in results:
        print(
            f"{r['label']:<42} | "
            f"${r['sw_final']:>9,.2f} | "
            f"{r['sw_return_pct']:>+8.2f}% | "
            f"{r['sw_max_dd']:>6.2f}% | "
            f"{r['sw_win_rate']:>6.2f}% | "
            f"{r['sw_pf']:>6.2f} | "
            f"{r['iso_return_pct']:>+7.2f}% | "
            f"{r['retrace_hits']:>5d}"
        )
    print("=" * 116)

    # Print per-coin comparison for Baseline vs best Retrace scenario
    baseline = results[0]
    best = max(results[1:], key=lambda x: x["sw_return_pct"])
    print(f"\nPer-Coin Breakdown: Baseline vs Best ({best['label']})")
    print("-" * 102)
    print(f"{'Symbol':<10} | {'Base Ret%':>9} {'Base PF':>7} {'Base DD%':>8} | {'New Ret%':>9} {'New PF':>7} {'New DD%':>8} {'Hits':>5} | {'Delta':>8}")
    print("-" * 102)
    for b, n in zip(baseline["per_coin"], best["per_coin"]):
        delta = n["return_pct"] - b["return_pct"]
        print(
            f"{b['symbol']:<10} | "
            f"{b['return_pct']:>+8.2f}% {b['pf']:>7.2f} {b['max_dd']:>7.2f}% | "
            f"{n['return_pct']:>+8.2f}% {n['pf']:>7.2f} {n['max_dd']:>7.2f}% {n['retrace_hits']:>5d} | "
            f"{delta:>+7.2f}%"
        )


if __name__ == "__main__":
    main()
