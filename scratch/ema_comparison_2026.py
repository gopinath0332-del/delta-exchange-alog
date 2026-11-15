import sys, os, time, datetime, logging
from pathlib import Path
import pandas as pd
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent))
from core.config import get_config
from core.logger import setup_logging
from backtest.engine import BacktestEngine
from backtest.data_loader import DataLoader
from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy
from backtest.metrics import calculate_metrics

# Silence logger to keep output fast and clean
logging.disable(logging.CRITICAL)

data_root = Path(r'D:\Workspace\crypto-backtest-data\Futures')

portfolio_coins = [
    # ── 1h ──────────────────────────────────────────────────────
    {"symbol": "PIPPINUSD",  "timeframe": "1h", "leverage": 5},
    {"symbol": "BANKUSD",    "timeframe": "1h", "leverage": 5},
    {"symbol": "SKYAIUSD",   "timeframe": "1h", "leverage": 5},
    {"symbol": "RIVERUSD",   "timeframe": "1h", "leverage": 5},
    {"symbol": "BEATUSD",    "timeframe": "1h", "leverage": 5},
    {"symbol": "SNDKBUSD",   "timeframe": "1h", "leverage": 5},
    # ── 2h ──────────────────────────────────────────────────────
    {"symbol": "HUSD",       "timeframe": "2h", "leverage": 5},
    {"symbol": "EVAAUSD",    "timeframe": "2h", "leverage": 5},
    {"symbol": "ZECUSD",     "timeframe": "2h", "leverage": 5},
    {"symbol": "PIUSD",      "timeframe": "2h", "leverage": 5},
    # ── 4h ──────────────────────────────────────────────────────
    {"symbol": "DEEPUSD",    "timeframe": "4h", "leverage": 5},
    {"symbol": "NVDAXUSD",   "timeframe": "4h", "leverage": 5},
]

tf_to_sub = {
    "1h": "delta_crypto_data_1H",
    "2h": "delta_crypto_data_2H",
    "4h": "delta_crypto_data_4H",
    "6h": "delta_crypto_data_6H",
}

# 2026-01-01 00:00:00 UTC timestamp = 1767225600
YEAR_2026_START = 1767225600

def load_coin_data(symbol, timeframe):
    sub = tf_to_sub[timeframe]
    csv_path = data_root / sub / f"{symbol}_{timeframe}.csv"
    if not csv_path.exists():
        # Fallback to local
        csv_path = Path(r"d:\Workspace\delta-exchange-alog\data\historical") / timeframe / f"{symbol}_{timeframe}.csv"
    if not csv_path.exists():
        return None
    loader = DataLoader(str(csv_path.parent))
    df = loader.load_data(csv_path)
    if df.empty:
        return None
    return apply_heikin_ashi(df)

def run_backtest_with_ema(df, symbol, timeframe, leverage, ema_length):
    strategy = DonchianChannelStrategy()
    strategy.timeframe = timeframe
    if hasattr(strategy, '_update_bars_per_day'):
        strategy._update_bars_per_day(timeframe)
    strategy.leverage = leverage
    strategy.ema_length = ema_length

    engine = BacktestEngine(strategy, symbol, timeframe, "donchian_channel", leverage=leverage)
    engine.initial_capital = 1000.0
    engine.equity = 1000.0

    trades, equity_df = engine.run(df)
    
    # Filter trades to current year 2026 (entry_time >= 2026-01-01)
    # Parse trade time if needed, or if engine ran across data
    # Each trade has 'Entry Time' formatted 'DD-MM-YY HH:MM'
    # '26' year is 2026!
    # Let's filter trades strictly in 2026
    trades_2026 = []
    for t in trades:
        entry_str = t.get('Entry Time', '')
        # Check if year is 26
        # Format: '05-01-26 14:00' -> year part is '26'
        parts = entry_str.split(' ')[0].split('-')
        if len(parts) == 3 and parts[2] == '26':
            trades_2026.append(t)
        elif len(parts) == 3 and parts[2] not in ['24', '25']:
            trades_2026.append(t)

    # Calculate metrics on 2026 trades
    pnl = sum(t.get('Profit/Loss', 0) for t in trades_2026)
    wins = [t for t in trades_2026 if t.get('Profit/Loss', 0) > 0]
    losses = [t for t in trades_2026 if t.get('Profit/Loss', 0) < 0]
    wr = len(wins) / len(trades_2026) * 100 if trades_2026 else 0
    gross_win = sum(t.get('Profit/Loss', 0) for t in wins)
    gross_loss = abs(sum(t.get('Profit/Loss', 0) for t in losses))
    pf = gross_win / gross_loss if gross_loss > 0 else 999.0

    # Max DD on 2026 trades
    eq = 1000.0
    peak = 1000.0
    max_dd = 0.0
    for t in trades_2026:
        eq += t.get('Profit/Loss', 0)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak * 100
        if dd > max_dd:
            max_dd = dd

    # Sharpe on trade returns
    rets = [t.get('Return %', 0) for t in trades_2026]
    sharpe = np.mean(rets) / (np.std(rets) + 1e-9) * np.sqrt(len(rets)) if len(rets) > 1 else 0

    return {
        'symbol': symbol,
        'timeframe': timeframe,
        'ema_length': ema_length,
        'trades': len(trades_2026),
        'net_pnl': round(pnl, 2),
        'return_pct': round((pnl / 1000.0) * 100, 2),
        'win_rate': round(wr, 1),
        'profit_factor': round(pf, 2),
        'max_dd': round(max_dd, 2),
        'sharpe': round(float(sharpe), 2),
        'raw_trades': trades_2026
    }

# 1. Preload data for all 12 coins
print("Loading data for all portfolio coins...")
coin_dfs = {}
for c in portfolio_coins:
    sym = c['symbol']
    tf = c['timeframe']
    df = load_coin_data(sym, tf)
    if df is not None:
        coin_dfs[f"{sym}_{tf}"] = df
        print(f"  {sym} ({tf}): loaded {len(df)} bars")
    else:
        print(f"  {sym} ({tf}): FAILED to load")

# 2. Compare EMA 100 vs EMA 200
print("\nRunning backtest for EMA 100 vs EMA 200 (Current Year 2026)...")
results_100 = {}
results_200 = {}

for c in portfolio_coins:
    key = f"{c['symbol']}_{c['timeframe']}"
    if key not in coin_dfs:
        continue
    df = coin_dfs[key]
    r100 = run_backtest_with_ema(df, c['symbol'], c['timeframe'], c['leverage'], 100)
    r200 = run_backtest_with_ema(df, c['symbol'], c['timeframe'], c['leverage'], 200)
    results_100[key] = r100
    results_200[key] = r200

# Save comparison table
comparison_rows = []
for c in portfolio_coins:
    key = f"{c['symbol']}_{c['timeframe']}"
    if key not in results_100:
        continue
    r1 = results_100[key]
    r2 = results_200[key]
    pnl_diff = r2['net_pnl'] - r1['net_pnl']
    better = "EMA 200" if pnl_diff > 0 else ("EMA 100" if pnl_diff < 0 else "TIE")
    comparison_rows.append({
        'Symbol': c['symbol'],
        'TF': c['timeframe'],
        'Trades (100)': r1['trades'],
        'Trades (200)': r2['trades'],
        'Win% (100)': r1['win_rate'],
        'Win% (200)': r2['win_rate'],
        'PF (100)': r1['profit_factor'],
        'PF (200)': r2['profit_factor'],
        'MaxDD% (100)': r1['max_dd'],
        'MaxDD% (200)': r2['max_dd'],
        'PnL $ (100)': r1['net_pnl'],
        'PnL $ (200)': r2['net_pnl'],
        'Diff ($)': round(pnl_diff, 2),
        'Better': better
    })

comp_df = pd.DataFrame(comparison_rows)

# Combined portfolio totals for 100 vs 200
def calc_portfolio_totals(res_dict, ema_len):
    all_tr = []
    for k, v in res_dict.items():
        all_tr.extend(v['raw_trades'])
    pnl_tot = sum(t.get('Profit/Loss', 0) for t in all_tr)
    wins = [t for t in all_tr if t.get('Profit/Loss', 0) > 0]
    losses = [t for t in all_tr if t.get('Profit/Loss', 0) < 0]
    wr = len(wins) / len(all_tr) * 100 if all_tr else 0
    gw = sum(t.get('Profit/Loss', 0) for t in wins)
    gl = abs(sum(t.get('Profit/Loss', 0) for t in losses))
    pf = gw / gl if gl > 0 else 999.0
    
    # Portfolio Max DD
    def parse_time(t_str):
        try:
            return time.mktime(time.strptime(t_str, '%d-%m-%y %H:%M'))
        except:
            return 0
    all_tr.sort(key=lambda x: parse_time(x.get('Exit Time', '')))
    
    eq = 1000.0
    peak = 1000.0
    max_dd = 0.0
    for t in all_tr:
        eq += t.get('Profit/Loss', 0)
        if eq > peak:
            peak = eq
        dd = (peak - eq) / peak * 100
        if dd > max_dd:
            max_dd = dd

    return {
        'EMA': ema_len,
        'Trades': len(all_tr),
        'Net PnL ($)': round(pnl_tot, 2),
        'Return %': round((pnl_tot / 1000.0) * 100, 2),
        'Win Rate %': round(wr, 1),
        'Profit Factor': round(pf, 2),
        'Max DD %': round(max_dd, 2)
    }

port_100 = calc_portfolio_totals(results_100, 100)
port_200 = calc_portfolio_totals(results_200, 200)

print("\n" + "="*85)
print("COIN-BY-COIN COMPARISON: EMA 100 vs EMA 200 (Current Year 2026)")
print("="*85)
print(comp_df.to_string(index=False))

print("\n" + "="*85)
print("PORTFOLIO LEVEL COMPARISON")
print("="*85)
port_df = pd.DataFrame([port_100, port_200])
print(port_df.to_string(index=False))

# 3. Parameter sweep across EMA lengths: [20, 50, 75, 100, 125, 150, 175, 200, 250, 300]
print("\n" + "="*85)
print("GRID SEARCH: Testing EMA lengths [20, 50, 75, 100, 125, 150, 175, 200, 250, 300]...")
print("="*85)
lengths = [20, 50, 75, 100, 125, 150, 175, 200, 250, 300]
grid_results = []

for L in lengths:
    batch_res = {}
    for c in portfolio_coins:
        key = f"{c['symbol']}_{c['timeframe']}"
        if key in coin_dfs:
            batch_res[key] = run_backtest_with_ema(coin_dfs[key], c['symbol'], c['timeframe'], c['leverage'], L)
    port_stat = calc_portfolio_totals(batch_res, L)
    grid_results.append(port_stat)
    print(f"  EMA {L:3d} -> PnL: ${port_stat['Net PnL ($)']:>9.2f} | Return: {port_stat['Return %']:>8.2f}% | WR: {port_stat['Win Rate %']:>5.1f}% | PF: {port_stat['Profit Factor']:>4.2f} | MaxDD: {port_stat['Max DD %']:>5.2f}% | Trades: {port_stat['Trades']}")

grid_df = pd.DataFrame(grid_results)

# Save all results to scratch for structured reporting
comp_df.to_csv(r"d:\Workspace\delta-exchange-alog\scratch\ema_100_vs_200_by_coin.csv", index=False)
port_df.to_csv(r"d:\Workspace\delta-exchange-alog\scratch\ema_portfolio_totals.csv", index=False)
grid_df.to_csv(r"d:\Workspace\delta-exchange-alog\scratch\ema_grid_search.csv", index=False)

print("\nDone! Results saved to scratch folder.")
