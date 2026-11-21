#!/usr/bin/env python3
"""
Comprehensive Backtesting Script for OILUSD & Portfolio Inclusion Analysis
"""

import sys
import os
import time
import json
from pathlib import Path
from datetime import datetime, timezone

import pandas as pd
import numpy as np

# UTC timezone
os.environ['TZ'] = 'UTC'
if hasattr(time, 'tzset'):
    time.tzset()

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.config import get_config
from core.logger import setup_logging, get_logger
from backtest.data_loader import DataLoader
from backtest.engine import BacktestEngine
from backtest.metrics import calculate_metrics
from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy

setup_logging(log_level="WARNING")
logger = get_logger("oilusd_test")

ROOT = Path(__file__).resolve().parent.parent

def load_data(symbol: str, tf: str, candle_type: str = "heikin_ashi", days_filter: int = None):
    # Try data/historical/{tf} first, then D:/Workspace/crypto-backtest-data/Futures
    p = ROOT / "data" / "historical" / tf / f"{symbol}_{tf}.csv"
    if not p.exists():
        tf_u = tf.upper()
        p = Path(f"D:/Workspace/crypto-backtest-data/Futures/delta_crypto_data_{tf_u}/{symbol}_{tf}.csv")
    if not p.exists():
        return None
    
    loader = DataLoader(str(p.parent))
    df = loader.load_data(p)
    if df.empty:
        return None
        
    if days_filter:
        now_ts = int(time.time())
        cutoff = now_ts - (days_filter * 86400)
        df = df[df["time"] >= cutoff].reset_index(drop=True)
        
    if candle_type == "heikin_ashi":
        df = apply_heikin_ashi(df)
        
    return df

def test_donchian_single(symbol: str, tf: str, candle_type: str = "heikin_ashi", 
                         sl_pct=None, pnl_exit=102, enter_period=20, exit_period=10,
                         ema_len=100, wallet=1000.0, leverage=5, df=None):
    if df is None:
        df = load_data(symbol, tf, candle_type)
    if df is None or len(df) < 50:
        return None
        
    strategy = DonchianChannelStrategy(symbol=symbol)
    strategy.symbol = symbol
    strategy.timeframe = tf
    if hasattr(strategy, "_update_bars_per_day"):
        strategy._update_bars_per_day(tf)
    strategy.leverage = leverage
    strategy.stop_loss_pct = sl_pct
    strategy.pnl_exit_pct = pnl_exit
    strategy.enter_period = enter_period
    strategy.exit_period = exit_period
    strategy.ema_length = ema_len
    
    cfg = get_config()
    orig_cap = cfg.backtesting.initial_capital
    cfg.backtesting.initial_capital = wallet
    
    engine = BacktestEngine(strategy, symbol, tf, "donchian_channel", leverage=leverage)
    engine.initial_capital = wallet
    engine.equity = wallet
    
    trades, equity_df = engine.run(df)
    cfg.backtesting.initial_capital = orig_cap
    
    metrics = calculate_metrics(
        strategy_name=f"donchian_channel ({symbol})",
        initial_capital=wallet,
        final_capital=engine.equity,
        trades=trades,
        equity_df=equity_df,
        data_df=df
    )
    metrics["symbol"] = symbol
    metrics["timeframe"] = tf
    metrics["candle_type"] = candle_type
    metrics["sl_pct"] = sl_pct
    metrics["pnl_exit"] = pnl_exit
    metrics["enter_period"] = enter_period
    metrics["exit_period"] = exit_period
    metrics["_trades"] = trades
    metrics["_equity_df"] = equity_df
    return metrics

def run_matrix_tests():
    print("=================================================================")
    print("1. MATRIX TESTING OILUSD ACROSS TIMEFRAMES & CANDLE TYPES")
    print("=================================================================")
    
    results = []
    for tf in ["1h", "2h", "4h", "6h"]:
        for ct in ["heikin_ashi", "standard"]:
            m = test_donchian_single("OILUSD", tf, candle_type=ct, sl_pct=None, pnl_exit=102)
            if m:
                results.append({
                    "Timeframe": tf,
                    "Candles": ct,
                    "Return %": m["Total Return %"],
                    "Sharpe": m["Sharpe Ratio"],
                    "Sortino": m["Sortino Ratio"],
                    "Max DD %": m["Max Drawdown %"],
                    "Win Rate %": m["Win Rate %"],
                    "PF": m["Profit Factor"],
                    "Trades": m["Number of Trades"],
                    "Final $": m["Final Capital"]
                })
    res_df = pd.DataFrame(results)
    print(res_df.to_string(index=False))
    return results

def run_parameter_tuning():
    print("\n=================================================================")
    print("2. PARAMETER TUNING ON OILUSD (Stop Loss & PnL Exit & Channel)")
    print("=================================================================")
    
    results = []
    # Test on 1h and 2h (top candidates)
    for tf in ["1h", "2h"]:
        for sl in [None, 0.20, 0.30, 0.50]:
            for pnl in [None, 50, 102]:
                for enter, exit_p in [(20, 10), (15, 8), (25, 12)]:
                    m = test_donchian_single("OILUSD", tf, candle_type="heikin_ashi",
                                             sl_pct=sl, pnl_exit=pnl,
                                             enter_period=enter, exit_period=exit_p)
                    if m:
                        results.append({
                            "TF": tf,
                            "SL": sl if sl is not None else "None",
                            "PnL Exit": pnl if pnl is not None else "None",
                            "Channel": f"{enter}/{exit_p}",
                            "Return %": m["Total Return %"],
                            "Sharpe": m["Sharpe Ratio"],
                            "Sortino": m["Sortino Ratio"],
                            "Max DD %": m["Max Drawdown %"],
                            "Win Rate %": m["Win Rate %"],
                            "PF": m["Profit Factor"],
                            "Trades": m["Number of Trades"]
                        })
    df_params = pd.DataFrame(results).sort_values(by="Sharpe", ascending=False)
    print("TOP 15 PARAMETER SETTINGS BY SHARPE:")
    print(df_params.head(15).to_string(index=False))
    return df_params

def run_alternative_strategies():
    print("\n=================================================================")
    print("3. ALTERNATIVE STRATEGIES ON OILUSD (1h & 2h)")
    print("=================================================================")
    from strategies.bb_breakout_strategy import BBBreakoutStrategy
    from strategies.ema_channel_strategy import EMAChannelStrategy
    from strategies.cci_ema_strategy import CCIEMAStrategy
    from strategies.double_dip_rsi import DoubleDipRSIStrategy
    from strategies.macd_psar_100ema_strategy import MACDPSAR100EMAStrategy

    strat_classes = [
        ("bb_breakout", BBBreakoutStrategy),
        ("ema_channel", EMAChannelStrategy),
        ("cci_ema", CCIEMAStrategy),
        ("double_dip_rsi", DoubleDipRSIStrategy),
        ("macd_psar", MACDPSAR100EMAStrategy),
    ]

    alt_results = []
    for tf in ["1h", "2h"]:
        df = load_data("OILUSD", tf, "standard")
        if df is None:
            continue
        for sname, sclass in strat_classes:
            try:
                strat = sclass()
                strat.symbol = "OILUSD"
                strat.timeframe = tf
                if hasattr(strat, "_update_bars_per_day"):
                    strat._update_bars_per_day(tf)
                strat.leverage = 5
                
                cfg = get_config()
                orig_cap = cfg.backtesting.initial_capital
                cfg.backtesting.initial_capital = 1000.0
                
                engine = BacktestEngine(strat, "OILUSD", tf, sname, leverage=5)
                trades, equity_df = engine.run(df)
                cfg.backtesting.initial_capital = orig_cap
                
                m = calculate_metrics(f"{sname} (OILUSD)", 1000.0, engine.equity, trades, equity_df, df)
                alt_results.append({
                    "Strategy": sname,
                    "TF": tf,
                    "Return %": m["Total Return %"],
                    "Sharpe": m["Sharpe Ratio"],
                    "Sortino": m["Sortino Ratio"],
                    "Max DD %": m["Max Drawdown %"],
                    "Win Rate %": m["Win Rate %"],
                    "PF": m["Profit Factor"],
                    "Trades": m["Number of Trades"]
                })
            except Exception as e:
                pass
    alt_df = pd.DataFrame(alt_results).sort_values(by="Return %", ascending=False)
    print(alt_df.to_string(index=False))

def run_portfolio_comparison():
    print("\n=================================================================")
    print("4. PORTFOLIO IMPACT ANALYSIS (CURRENT 10-COIN VS + OILUSD)")
    print("=================================================================")
    
    # Active 10 coins from settings.yaml
    active_portfolio = [
        {"symbol": "SKYAIUSD", "timeframe": "1h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "RIVERUSD", "timeframe": "1h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "BEATUSD",  "timeframe": "1h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "SNDKBUSD", "timeframe": "1h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "HUSD",     "timeframe": "2h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "EVAAUSD",  "timeframe": "2h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "ZECUSD",   "timeframe": "2h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "PIUSD",    "timeframe": "2h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "DEEPUSD",  "timeframe": "4h", "candle_type": "heikin_ashi", "leverage": 5},
        {"symbol": "NVDAXUSD", "timeframe": "4h", "candle_type": "heikin_ashi", "leverage": 5},
    ]
    
    # 1. Backtest each coin over the OILUSD period (since 2026-09-30, ~51 days)
    # and over the full available period (1 year)
    oil_launch_ts = int(datetime(2026, 9, 30, tzinfo=timezone.utc).timestamp())
    
    print("\n-- Running Overlapping Period (Sept 30, 2026 - Present, ~52 days) --")
    portfolio_metrics = []
    for c in active_portfolio:
        df = load_data(c["symbol"], c["timeframe"], c["candle_type"])
        if df is not None:
            df_overlap = df[df["time"] >= oil_launch_ts].reset_index(drop=True)
            m = test_donchian_single(c["symbol"], c["timeframe"], c["candle_type"], df=df_overlap)
            if m:
                portfolio_metrics.append(m)
                
    # Run OILUSD
    oil_1h = test_donchian_single("OILUSD", "1h", "heikin_ashi")
    oil_2h = test_donchian_single("OILUSD", "2h", "heikin_ashi")
    
    def evaluate_portfolio(metrics_list, label):
        wallet = 1000.0
        coin_pnls = [m["Final Capital"] - m["Initial Capital"] for m in metrics_list]
        tot_pnl = sum(coin_pnls)
        tot_return = (tot_pnl / wallet) * 100
        
        # Build combined daily equity curve
        daily_series = []
        for m in metrics_list:
            eq = m.get("_equity_df")
            if eq is not None and not eq.empty:
                eq = eq.copy()
                if not pd.api.types.is_datetime64_any_dtype(eq["time"]):
                    eq["time"] = pd.to_datetime(eq["time"], errors="coerce")
                eq = eq.dropna(subset=["time"]).set_index("time")
                daily = eq["equity"].resample("D").last().ffill()
                daily_series.append(daily - wallet)
        if daily_series:
            comb = pd.concat(daily_series, axis=1, sort=True).ffill().fillna(0)
            port_eq = wallet + comb.sum(axis=1)
            # Daily returns
            pct_chg = port_eq.pct_change().dropna()
            sharpe = (pct_chg.mean() / pct_chg.std() * np.sqrt(365)) if pct_chg.std() > 0 else 0
            neg_ret = pct_chg[pct_chg < 0]
            sortino = (pct_chg.mean() / neg_ret.std() * np.sqrt(365)) if (len(neg_ret) > 0 and neg_ret.std() > 0) else 0
            # Max DD
            roll_max = port_eq.cummax()
            dd = (port_eq - roll_max) / roll_max
            max_dd = abs(dd.min()) * 100
        else:
            sharpe, sortino, max_dd = 0, 0, 0
            
        tot_trades = sum(m.get("Number of Trades", 0) for m in metrics_list)
        total_wins = sum(round(m.get("Number of Trades", 0) * m.get("Win Rate %", 0) / 100) for m in metrics_list)
        win_rate = (total_wins / tot_trades * 100) if tot_trades > 0 else 0
        
        print(f"[{label}]")
        print(f"  Coins: {len(metrics_list)}")
        print(f"  Total PnL: ${tot_pnl:+.2f} ({tot_return:+.2f}%)")
        print(f"  Portfolio Sharpe: {sharpe:.2f}")
        print(f"  Portfolio Sortino: {sortino:.2f}")
        print(f"  Portfolio Max DD: {max_dd:.2f}%")
        print(f"  Total Trades: {tot_trades}")
        print(f"  Aggregate Win Rate: {win_rate:.2f}%")
        print()
        return {
            "Label": label, "Coins": len(metrics_list), "PnL": tot_pnl, "Return %": tot_return,
            "Sharpe": sharpe, "Sortino": sortino, "Max DD %": max_dd, "Trades": tot_trades, "Win Rate %": win_rate
        }

    base_summary = evaluate_portfolio(portfolio_metrics, "Baseline (Current 10 Coins)")
    if oil_1h:
        oil1_summary = evaluate_portfolio(portfolio_metrics + [oil_1h], "Portfolio + OILUSD (1H HA)")
    if oil_2h:
        oil2_summary = evaluate_portfolio(portfolio_metrics + [oil_2h], "Portfolio + OILUSD (2H HA)")

    # 5. Correlation analysis
    print("\n=================================================================")
    print("5. CORRELATION ANALYSIS (OILUSD vs EXISTING PORTFOLIO ASSETS)")
    print("=================================================================")
    # Extract daily close returns for all assets during overlapping period
    asset_returns = {}
    for c in active_portfolio:
        df = load_data(c["symbol"], "1h", "standard")
        if df is not None:
            df_sub = df[df["time"] >= oil_launch_ts].copy()
            df_sub["datetime"] = pd.to_datetime(df_sub["time"], unit="s")
            df_sub = df_sub.set_index("datetime")
            daily_close = df_sub["close"].resample("D").last()
            asset_returns[c["symbol"]] = daily_close.pct_change()
            
    df_oil = load_data("OILUSD", "1h", "standard")
    if df_oil is not None:
        df_sub = df_oil[df_oil["time"] >= oil_launch_ts].copy()
        df_sub["datetime"] = pd.to_datetime(df_sub["time"], unit="s")
        df_sub = df_sub.set_index("datetime")
        daily_close = df_sub["close"].resample("D").last()
        asset_returns["OILUSD"] = daily_close.pct_change()
        
    corr_df = pd.DataFrame(asset_returns).corr()
    print("Correlation with OILUSD:")
    if "OILUSD" in corr_df.columns:
        print(corr_df["OILUSD"].sort_values().to_string())

if __name__ == "__main__":
    run_matrix_tests()
    run_parameter_tuning()
    run_alternative_strategies()
    run_portfolio_comparison()
