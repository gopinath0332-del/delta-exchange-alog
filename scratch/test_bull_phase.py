import os
import sys
import glob
import pandas as pd
import numpy as np

sys.path.insert(0, r"D:\Workspace\delta-exchange-alog")
from run_crypto_momentum_backtest import CryptoMomentumBacktester

data_dir = r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H"
daily_dfs = CryptoMomentumBacktester.load_and_resample_daily(data_dir)

# Filter daily_dfs for dates <= 2025-10-31
bull_dfs = {}
for sym, df in daily_dfs.items():
    d_sub = df[df["dt"] <= "2025-10-31"].copy()
    if len(d_sub) >= 60:
        bull_dfs[sym] = d_sub

m_bull = CryptoMomentumBacktester(
    name="Crypto-Adapted 1D (Bull Market Phase: Jan-Oct 2025)",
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
    leverage=1.0,
)
prep = m_bull.precompute_indicators(bull_dfs)
res = m_bull.run_simulation(prep)

print("Bull Phase Performance (Jan 2025 - Oct 2025):")
print(f"Final Equity: ${res['final_equity']:,.2f}")
print(f"Total Return: {res['total_return_pct']:+.2f}%")
print(f"CAGR: {res['cagr_pct']:+.2f}%")
print(f"Max DD: {res['max_dd_pct']:.2f}%")
print(f"Sharpe: {res['sharpe']:.2f}")
print(f"Win Rate: {res['win_rate']:.1f}%")
print(f"Profit Factor: {res['profit_factor']:.2f}")
print(f"Trades: {res['total_trades']}")
