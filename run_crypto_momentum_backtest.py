#!/usr/bin/env python3
"""
Crypto Momentum Portfolio Backtester for Delta Exchange
========================================================
Implements and benchmarks the Donchian Breakout + High Momentum Selection
strategy (from nifty-portfolio) adapted for Delta Exchange Perpetual Futures.

Compares:
  1. Direct Nifty Port: Pure 20D Donchian + 52W High Filter (No BTC Regime)
  2. Crypto-Adapted 1D: 20D Donchian + 90D High Filter + BTC 50 EMA Regime Filter + Hard SL
  3. Crypto-Adapted 4H: 20-period 4H Breakout + 90-period High Filter + BTC 4H Regime Filter
"""

import os
import glob
import math
from dataclasses import dataclass
from typing import Dict, List, Optional, Tuple
import numpy as np
import pandas as pd
from tabulate import tabulate


@dataclass
class SimTrade:
    symbol: str
    entry_date: str
    exit_date: str
    entry_price: float
    exit_price: float
    position_size_usd: float
    pnl: float
    pnl_pct: float
    holding_bars: int
    exit_reason: str


class CryptoMomentumBacktester:
    def __init__(
        self,
        name: str = "Crypto Momentum",
        initial_capital: float = 10000.0,
        max_positions: int = 10,
        entry_len: int = 20,
        exit_len: int = 20,
        trend_lookback: int = 90,  # 90 days for crypto (or 252 for direct nifty comparison)
        within_high_pct: float = 15.0,
        use_btc_regime: bool = True,
        btc_ema_len: int = 50,
        max_loss_pct: float = 8.0,      # Hard stop loss %
        exit_on_stage2_break: bool = True,
        stage2_ema_len: int = 50,
        profit_lock_threshold_pct: float = 30.0,
        profit_lock_ema_len: int = 20,
        min_bars_history: int = 60,
        fee_pct: float = 0.0006,  # 0.06% taker fee + slippage per side (0.12% round trip)
        leverage: float = 1.0,
    ):
        self.name = name
        self.initial_capital = initial_capital
        self.max_positions = max_positions
        self.entry_len = entry_len
        self.exit_len = exit_len
        self.trend_lookback = trend_lookback
        self.within_high_pct = within_high_pct
        self.use_btc_regime = use_btc_regime
        self.btc_ema_len = btc_ema_len
        self.max_loss_pct = max_loss_pct
        self.exit_on_stage2_break = exit_on_stage2_break
        self.stage2_ema_len = stage2_ema_len
        self.profit_lock_threshold_pct = profit_lock_threshold_pct
        self.profit_lock_ema_len = profit_lock_ema_len
        self.min_bars_history = min_bars_history
        self.fee_pct = fee_pct
        self.leverage = leverage

    @staticmethod
    def load_and_resample_daily(data_folder: str) -> Dict[str, pd.DataFrame]:
        """Loads 4H CSV files and aggregates into standard 1D daily candles."""
        files = glob.glob(os.path.join(data_folder, "*.csv"))
        coin_dfs = {}

        for f in files:
            sym = os.path.basename(f).replace("_4h.csv", "").replace(".csv", "")
            try:
                df = pd.read_csv(f)
                if len(df) < 30:
                    continue
                # Date format: DD/MM/YYYY HH:MM:SS
                df["datetime"] = pd.to_datetime(df["date"] + " " + df["time"], format="%d/%m/%Y %H:%M:%S")
                df = df.sort_values("datetime").reset_index(drop=True)

                # Group by date for daily bars
                df["day"] = df["datetime"].dt.date
                daily = df.groupby("day").agg({
                    "open": "first",
                    "high": "max",
                    "low": "min",
                    "close": "last",
                    "volume": "sum",
                }).reset_index()

                daily["dt"] = pd.to_datetime(daily["day"])
                daily = daily.sort_values("dt").reset_index(drop=True)
                daily["symbol"] = sym
                coin_dfs[sym] = daily
            except Exception as e:
                continue

        return coin_dfs

    @staticmethod
    def load_4h_data(data_folder: str) -> Dict[str, pd.DataFrame]:
        """Loads raw 4H CSV files directly."""
        files = glob.glob(os.path.join(data_folder, "*.csv"))
        coin_dfs = {}

        for f in files:
            sym = os.path.basename(f).replace("_4h.csv", "").replace(".csv", "")
            try:
                df = pd.read_csv(f)
                if len(df) < 50:
                    continue
                df["dt"] = pd.to_datetime(df["date"] + " " + df["time"], format="%d/%m/%Y %H:%M:%S")
                df = df.sort_values("dt").reset_index(drop=True)
                df["symbol"] = sym
                coin_dfs[sym] = df
            except Exception as e:
                continue

        return coin_dfs

    def precompute_indicators(self, dfs: Dict[str, pd.DataFrame]) -> Dict[str, pd.DataFrame]:
        """Precomputes Donchian channels, Trend High, RVOL, EMAs."""
        prepared = {}
        for sym, df in dfs.items():
            if len(df) < self.min_bars_history:
                continue
            out = df.copy()
            # Numeric conversion
            for c in ["open", "high", "low", "close", "volume"]:
                out[c] = pd.to_numeric(out[c], errors="coerce")

            # Donchian Entry High & Exit Low (shifted by 1 for prior completed bar)
            out[f"high_{self.entry_len}"] = out["high"].rolling(window=self.entry_len, min_periods=self.entry_len).max()
            out[f"high_{self.entry_len}_prev"] = out[f"high_{self.entry_len}"].shift(1)

            out[f"low_{self.exit_len}"] = out["low"].rolling(window=self.exit_len, min_periods=self.exit_len).min()
            out[f"low_{self.exit_len}_prev"] = out[f"low_{self.exit_len}"].shift(1)

            # Trend High (e.g. 90-day high or 252-day high)
            min_p = min(30, self.trend_lookback)
            out["trend_high"] = out["high"].rolling(window=self.trend_lookback, min_periods=min_p).max()
            out["dist_trend_high_pct"] = ((out["close"] - out["trend_high"]) / out["trend_high"]) * 100.0

            # RVOL (Volume SMA 20)
            out["vol_sma_20"] = out["volume"].rolling(window=20, min_periods=5).mean()
            out["rvol"] = np.where(out["vol_sma_20"] > 0, out["volume"] / out["vol_sma_20"], 1.0)

            # EMAs
            out["ema_20"] = out["close"].ewm(span=20, adjust=False).mean()
            out["ema_50"] = out["close"].ewm(span=50, adjust=False).mean()
            out["ema_100"] = out["close"].ewm(span=100, adjust=False).mean()
            out["is_stage_2"] = (out["close"] > out["ema_50"]) & (out["ema_50"] > out["ema_100"])

            prepared[sym] = out

        return prepared

    def run_simulation(self, prepared_dfs: Dict[str, pd.DataFrame]) -> Dict:
        """Runs chronological multi-asset portfolio simulation."""
        # 1. Timeline of all dates
        all_dts = set()
        for df in prepared_dfs.values():
            all_dts.update(df["dt"])
        sorted_dts = sorted(list(all_dts))

        # 2. BTC Market Regime Map
        btc_regime_map = {}
        if "BTCUSD" in prepared_dfs:
            btc_df = prepared_dfs["BTCUSD"].copy()
            btc_df["btc_ema"] = btc_df["close"].ewm(span=self.btc_ema_len, adjust=False).mean()
            for _, r in btc_df.iterrows():
                btc_regime_map[r["dt"]] = bool(r["close"] >= r["btc_ema"])

        # 3. Quick lookup map: sym -> dt -> row
        coin_dt_maps = {}
        for sym, df in prepared_dfs.items():
            coin_dt_maps[sym] = df.set_index("dt")

        # State
        cash = self.initial_capital
        positions = {}  # sym -> {qty, entry_px, entry_dt, invested_usd, margin_usd, peak_px}
        closed_trades: List[SimTrade] = []
        equity_curve: List[Dict] = []

        pending_exits = {}    # sym -> reason
        pending_entries = []  # list of (sym, close_px, composite_score, low_prev)

        for cur_idx, cur_dt in enumerate(sorted_dts):
            dt_str = cur_dt.strftime("%Y-%m-%d %H:%M") if hasattr(cur_dt, "hour") and cur_dt.hour > 0 else cur_dt.strftime("%Y-%m-%d")

            # -------------------------------------------------------------
            # STEP A: Execute Pending Exits at Today's OPEN
            # -------------------------------------------------------------
            for sym, reason in list(pending_exits.items()):
                if sym in positions and sym in coin_dt_maps:
                    c_map = coin_dt_maps[sym]
                    if cur_dt in c_map.index:
                        row = c_map.loc[cur_dt]
                        open_px = float(row["open"])
                        pos = positions.pop(sym)

                        # P&L calculation with fee
                        exit_fee = open_px * pos["qty"] * self.fee_pct
                        entry_fee = pos["entry_fee"]
                        raw_pnl = (open_px - pos["entry_px"]) * pos["qty"]
                        net_pnl = raw_pnl - (entry_fee + exit_fee)
                        net_pnl_pct = (net_pnl / pos["margin_usd"]) * 100.0

                        cash += (pos["margin_usd"] + net_pnl)
                        holding_bars = cur_idx - pos["entry_idx"]

                        closed_trades.append(
                            SimTrade(
                                symbol=sym,
                                entry_date=pos["entry_date_str"],
                                exit_date=dt_str,
                                entry_price=pos["entry_px"],
                                exit_price=open_px,
                                position_size_usd=pos["notional_usd"],
                                pnl=net_pnl,
                                pnl_pct=net_pnl_pct,
                                holding_bars=holding_bars,
                                exit_reason=reason,
                            )
                        )
            pending_exits.clear()

            # -------------------------------------------------------------
            # STEP B: Execute Pending Entries at Today's OPEN
            # -------------------------------------------------------------
            # Calculate open positions value
            unrealized_pnl = 0.0
            for s, p in positions.items():
                if s in coin_dt_maps and cur_dt in coin_dt_maps[s].index:
                    cur_px = float(coin_dt_maps[s].loc[cur_dt]["open"])
                    unrealized_pnl += (cur_px - p["entry_px"]) * p["qty"]

            total_equity = cash + sum(p["margin_usd"] for p in positions.values()) + unrealized_pnl
            available_slots = self.max_positions - len(positions)

            if available_slots > 0 and pending_entries:
                slot_budget = (total_equity / self.max_positions)
                for entry_cand in pending_entries:
                    if available_slots <= 0 or cash < slot_budget:
                        break
                    sym = entry_cand[0]
                    if sym in positions or sym not in coin_dt_maps:
                        continue

                    c_map = coin_dt_maps[sym]
                    if cur_dt in c_map.index:
                        row = c_map.loc[cur_dt]
                        open_px = float(row["open"])
                        if open_px <= 0:
                            continue

                        margin_allocated = min(slot_budget, cash)
                        notional_val = margin_allocated * self.leverage
                        qty = notional_val / open_px
                        entry_fee = notional_val * self.fee_pct

                        cash -= margin_allocated
                        positions[sym] = {
                            "qty": qty,
                            "entry_px": open_px,
                            "entry_date_str": dt_str,
                            "entry_idx": cur_idx,
                            "notional_usd": notional_val,
                            "margin_usd": margin_allocated,
                            "entry_fee": entry_fee,
                            "peak_px": open_px,
                        }
                        available_slots -= 1
            pending_entries.clear()

            # -------------------------------------------------------------
            # STEP C: Evaluate Signals at Bar CLOSE
            # -------------------------------------------------------------
            is_btc_bullish = True
            if self.use_btc_regime and btc_regime_map:
                is_btc_bullish = btc_regime_map.get(cur_dt, False)

            todays_candidates = []

            for sym, df_map in coin_dt_maps.items():
                if cur_dt not in df_map.index:
                    continue

                row = df_map.loc[cur_dt]
                close = float(row["close"])
                high_prev = float(row.get(f"high_{self.entry_len}_prev", 0))
                low_prev = float(row.get(f"low_{self.exit_len}_prev", 0))
                dist_high = float(row.get("dist_trend_high_pct", -999))
                rvol = float(row.get("rvol", 1.0))
                is_stage_2 = bool(row.get("is_stage_2", False))
                ema_20 = float(row.get("ema_20", 0))
                ema_50 = float(row.get("ema_50", 0))

                # Check Exits on Active Positions
                if sym in positions:
                    pos = positions[sym]
                    entry_px = pos["entry_px"]
                    pos["peak_px"] = max(pos["peak_px"], close)
                    unrealized_ret_pct = ((close - entry_px) / entry_px) * 100.0

                    # 1. Hard Stop Loss
                    if self.max_loss_pct > 0 and unrealized_ret_pct <= -self.max_loss_pct:
                        pending_exits[sym] = f"Hard Stop (-{self.max_loss_pct:.1f}%)"
                    # 2. Profit Lock: If gained >= threshold and falls below 20 EMA
                    elif self.profit_lock_threshold_pct > 0 and unrealized_ret_pct >= self.profit_lock_threshold_pct and ema_20 > 0 and close < ema_20:
                        pending_exits[sym] = f"Profit Lock (+{unrealized_ret_pct:.1f}% & Close < 20 EMA)"
                    # 3. Stage 2 Trend Breakdown (Close < 50 EMA)
                    elif self.exit_on_stage2_break and ema_50 > 0 and close < ema_50:
                        pending_exits[sym] = f"Stage 2 Breakdown (Close < 50 EMA)"
                    # 4. Donchian Channel Exit (Close < 20-Day Low)
                    elif close < low_prev and low_prev > 0:
                        pending_exits[sym] = f"Donchian Low Breakdown ({self.exit_len} bars)"

                # Check Entry Breakouts (Only if BTC Regime is Bullish)
                elif is_btc_bullish:
                    is_breakout = close > high_prev and high_prev > 0
                    passes_trend = dist_high >= -self.within_high_pct
                    passes_stage2 = is_stage_2 if self.exit_on_stage2_break else True

                    if is_breakout and passes_trend and passes_stage2:
                        breakout_pct = ((close - high_prev) / high_prev) * 100.0
                        score = breakout_pct * max(rvol, 0.1)
                        todays_candidates.append((sym, close, score, low_prev))

            # Rank by Composite Score (Breakout% * RVOL)
            todays_candidates.sort(key=lambda x: x[2], reverse=True)
            pending_entries = todays_candidates

            # -------------------------------------------------------------
            # STEP D: Mark-to-Market Equity at Close
            # -------------------------------------------------------------
            eod_unrealized = 0.0
            for s, p in positions.items():
                if s in coin_dt_maps and cur_dt in coin_dt_maps[s].index:
                    c_px = float(coin_dt_maps[s].loc[cur_dt]["close"])
                    eod_unrealized += (c_px - p["entry_px"]) * p["qty"]

            eod_equity = cash + sum(p["margin_usd"] for p in positions.values()) + eod_unrealized
            equity_curve.append({
                "dt": cur_dt,
                "equity": eod_equity,
                "cash": cash,
                "positions_count": len(positions),
                "unrealized_pnl": eod_unrealized,
            })

        return self.compile_results(closed_trades, equity_curve)

    def compile_results(self, trades: List[SimTrade], equity_curve: List[Dict]) -> Dict:
        """Calculates institutional portfolio performance statistics."""
        if not equity_curve:
            return {"error": "Empty equity curve"}

        df_eq = pd.DataFrame(equity_curve)
        final_equity = df_eq["equity"].iloc[-1]
        net_profit = final_equity - self.initial_capital
        total_return_pct = (net_profit / self.initial_capital) * 100.0

        # Drawdown
        df_eq["peak"] = df_eq["equity"].cummax()
        df_eq["dd"] = (df_eq["equity"] - df_eq["peak"]) / df_eq["peak"]
        max_dd_pct = df_eq["dd"].min() * 100.0

        # Returns & Sharpe
        df_eq["ret"] = df_eq["equity"].pct_change().fillna(0)
        days = (df_eq["dt"].iloc[-1] - df_eq["dt"].iloc[0]).total_seconds() / 86400.0
        years = max(days / 365.25, 0.1)
        cagr_pct = ((final_equity / self.initial_capital) ** (1.0 / years) - 1.0) * 100.0

        # Annualized Sharpe (assuming daily returns, Rf=5%)
        daily_rf = 0.05 / 365.25
        excess_ret = df_eq["ret"] - daily_rf
        std_ret = df_eq["ret"].std()
        sharpe = (excess_ret.mean() / std_ret * np.sqrt(365.25)) if std_ret > 0 else 0.0

        # Downside deviation for Sortino
        neg_ret = df_eq["ret"][df_eq["ret"] < 0]
        downside_std = neg_ret.std()
        sortino = (excess_ret.mean() / downside_std * np.sqrt(365.25)) if downside_std > 0 else 0.0

        # Calmar
        calmar = abs(cagr_pct / max_dd_pct) if max_dd_pct != 0 else 0.0

        # Trade stats
        total_trades = len(trades)
        wins = [t for t in trades if t.pnl > 0]
        losses = [t for t in trades if t.pnl <= 0]
        win_rate = (len(wins) / total_trades * 100.0) if total_trades > 0 else 0.0

        gross_win = sum(t.pnl for t in wins)
        gross_loss = abs(sum(t.pnl for t in losses))
        profit_factor = (gross_win / gross_loss) if gross_loss > 0 else (99.0 if gross_win > 0 else 0.0)

        avg_win_pct = np.mean([t.pnl_pct for t in wins]) if wins else 0.0
        avg_loss_pct = np.mean([t.pnl_pct for t in losses]) if losses else 0.0
        payoff_ratio = abs(avg_win_pct / avg_loss_pct) if avg_loss_pct != 0 else 0.0

        avg_bars = np.mean([t.holding_bars for t in trades]) if trades else 0.0
        best_trade = max([t.pnl_pct for t in trades]) if trades else 0.0
        worst_trade = min([t.pnl_pct for t in trades]) if trades else 0.0

        return {
            "name": self.name,
            "initial_capital": self.initial_capital,
            "final_equity": round(final_equity, 2),
            "net_profit": round(net_profit, 2),
            "total_return_pct": round(total_return_pct, 2),
            "cagr_pct": round(cagr_pct, 2),
            "max_dd_pct": round(max_dd_pct, 2),
            "sharpe": round(sharpe, 2),
            "sortino": round(sortino, 2),
            "calmar": round(calmar, 2),
            "profit_factor": round(profit_factor, 2),
            "total_trades": total_trades,
            "wins": len(wins),
            "losses": len(losses),
            "win_rate": round(win_rate, 2),
            "avg_win_pct": round(avg_win_pct, 2),
            "avg_loss_pct": round(avg_loss_pct, 2),
            "payoff_ratio": round(payoff_ratio, 2),
            "avg_holding_bars": round(avg_bars, 1),
            "best_trade_pct": round(best_trade, 2),
            "worst_trade_pct": round(worst_trade, 2),
            "equity_df": df_eq,
            "trades": trades,
        }


def run_comparative_backtests():
    data_dir = r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H"
    print(f"Loading data from {data_dir}...")

    # Load 1D daily candles
    daily_dfs = CryptoMomentumBacktester.load_and_resample_daily(data_dir)
    print(f"Loaded {len(daily_dfs)} coins for Daily simulation.")

    # Load 4H candles
    four_h_dfs = CryptoMomentumBacktester.load_4h_data(data_dir)
    print(f"Loaded {len(four_h_dfs)} coins for 4H simulation.")

    results = []

    # -------------------------------------------------------------
    # Model 1: Direct Nifty 500 Model (Unadapted on Crypto 1D)
    # Rules: 20D Donchian, 252-day/52W high lookback, 20D Low exit, No BTC filter, No hard stop
    # -------------------------------------------------------------
    print("\n[1/4] Running Model 1: Direct Nifty Strategy on Crypto (No BTC regime, 52W High)...")
    m1 = CryptoMomentumBacktester(
        name="1. Direct Nifty Rules (1D, No BTC Filter)",
        initial_capital=10000.0,
        max_positions=10,
        entry_len=20,
        exit_len=20,
        trend_lookback=252,  # 52 weeks
        within_high_pct=15.0,
        use_btc_regime=False,  # Blind to market regime
        max_loss_pct=0.0,      # No hard stop loss (exits only on 20D low)
        exit_on_stage2_break=False,
        profit_lock_threshold_pct=0.0,
        leverage=1.0,
    )
    prep_m1 = m1.precompute_indicators(daily_dfs)
    res_m1 = m1.run_simulation(prep_m1)
    results.append(res_m1)

    # -------------------------------------------------------------
    # Model 2: Crypto-Adapted 1D Momentum (Spot / 1x Leverage)
    # Rules: 20D Donchian, 90D High (15%), BTC 50 EMA Regime Filter, 8% Hard Stop, 50 EMA exit
    # -------------------------------------------------------------
    print("[2/4] Running Model 2: Crypto-Adapted 1D (BTC Regime + 90D High + 8% SL, 1x Lev)...")
    m2 = CryptoMomentumBacktester(
        name="2. Crypto-Adapted 1D (BTC Regime + SL, 1x)",
        initial_capital=10000.0,
        max_positions=10,
        entry_len=20,
        exit_len=20,
        trend_lookback=90,   # 90 days
        within_high_pct=15.0,
        use_btc_regime=True,  # BTC 50 EMA Filter
        btc_ema_len=50,
        max_loss_pct=8.0,     # 8% Hard Stop Loss
        exit_on_stage2_break=True,
        profit_lock_threshold_pct=25.0,
        leverage=1.0,
    )
    prep_m2 = m2.precompute_indicators(daily_dfs)
    res_m2 = m2.run_simulation(prep_m2)
    results.append(res_m2)

    # -------------------------------------------------------------
    # Model 3: Crypto-Adapted 1D with Controlled Leverage (2.0x Leverage)
    # -------------------------------------------------------------
    print("[3/4] Running Model 3: Crypto-Adapted 1D with 2x Leverage...")
    m3 = CryptoMomentumBacktester(
        name="3. Crypto-Adapted 1D (2x Leverage)",
        initial_capital=10000.0,
        max_positions=10,
        entry_len=20,
        exit_len=20,
        trend_lookback=90,
        within_high_pct=15.0,
        use_btc_regime=True,
        btc_ema_len=50,
        max_loss_pct=8.0,
        exit_on_stage2_break=True,
        profit_lock_threshold_pct=25.0,
        leverage=2.0,
    )
    prep_m3 = m3.precompute_indicators(daily_dfs)
    res_m3 = m3.run_simulation(prep_m3)
    results.append(res_m3)

    # -------------------------------------------------------------
    # Model 4: Fast Crypto 4H Momentum (4H Bars)
    # 20-period 4H breakout (~3.3 days), 90-period High (~15 days), BTC 4H 50 EMA filter
    # -------------------------------------------------------------
    print("[4/4] Running Model 4: Fast Crypto 4H Momentum (4H Execution, 1x Lev)...")
    m4 = CryptoMomentumBacktester(
        name="4. Fast Crypto 4H Momentum (4H Bars, 1x)",
        initial_capital=10000.0,
        max_positions=10,
        entry_len=20,
        exit_len=20,
        trend_lookback=90,  # 90 bars of 4H = 15 days
        within_high_pct=10.0,
        use_btc_regime=True,
        btc_ema_len=50,
        max_loss_pct=6.0,   # Tighter 6% stop on 4H
        exit_on_stage2_break=True,
        profit_lock_threshold_pct=20.0,
        leverage=1.0,
    )
    prep_m4 = m4.precompute_indicators(four_h_dfs)
    res_m4 = m4.run_simulation(prep_m4)
    results.append(res_m4)

    # -------------------------------------------------------------
    # Print Comparison Table
    # -------------------------------------------------------------
    print("\n" + "=" * 110)
    print("MOMENTUM PORTFOLIO STRATEGY: CRYPTO (DELTA EXCHANGE) COMPARATIVE BACKTEST RESULTS")
    print("=" * 110)

    summary_rows = []
    for r in results:
        summary_rows.append([
            r["name"],
            f"${r['final_equity']:,.2f}",
            f"{r['total_return_pct']:+.2f}%",
            f"{r['cagr_pct']:+.2f}%",
            f"{r['max_dd_pct']:.2f}%",
            f"{r['sharpe']:.2f}",
            f"{r['sortino']:.2f}",
            f"{r['profit_factor']:.2f}",
            f"{r['win_rate']:.1f}%",
            r["total_trades"],
            f"{r['avg_win_pct']:+.1f}%",
            f"{r['avg_loss_pct']:+.1f}%",
            f"{r['payoff_ratio']:.2f}x",
            f"{r['best_trade_pct']:+.1f}%",
        ])

    headers = [
        "Strategy Model",
        "Final Equity",
        "Return %",
        "CAGR %",
        "Max DD %",
        "Sharpe",
        "Sortino",
        "Profit Factor",
        "Win Rate",
        "Trades",
        "Avg Win",
        "Avg Loss",
        "Payoff",
        "Best Trade",
    ]
    print(tabulate(summary_rows, headers=headers, tablefmt="fancy_grid"))

    # Top winning trades inspection for Model 2
    print("\nTop 10 Winning Trades in Crypto-Adapted 1D (Model 2):")
    m2_trades = sorted(res_m2["trades"], key=lambda t: t.pnl_pct, reverse=True)[:10]
    trade_rows = []
    for t in m2_trades:
        trade_rows.append([
            t.symbol,
            t.entry_date,
            t.exit_date,
            f"${t.entry_price:.4f}",
            f"${t.exit_price:.4f}",
            f"{t.pnl_pct:+.2f}%",
            f"${t.pnl:+,.2f}",
            f"{t.holding_bars} days",
            t.exit_reason,
        ])
    print(tabulate(trade_rows, headers=["Symbol", "Entry", "Exit", "Entry Px", "Exit Px", "Return %", "PnL ($)", "Duration", "Exit Reason"], tablefmt="simple"))

    return results


if __name__ == "__main__":
    run_comparative_backtests()
