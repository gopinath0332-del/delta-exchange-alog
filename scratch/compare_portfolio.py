import sys, os, time, json
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
import pandas as pd
import numpy as np

from core.config import get_config
from core.logger import setup_logging
from backtest.engine import BacktestEngine
from backtest.data_loader import DataLoader
from backtest.metrics import calculate_metrics
from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy

setup_logging(log_level='ERROR')
data_root = Path(r'D:\Workspace\crypto-backtest-data\Futures')

tf_subfolders = {
    '1h': 'delta_crypto_data_1H',
    '2h': 'delta_crypto_data_2H',
    '4h': 'delta_crypto_data_4H',
    '6h': 'delta_crypto_data_6H',
}

base_coins = [
    {'symbol': 'PIPPINUSD', 'timeframe': '1h', 'leverage': 5},
    {'symbol': 'BANKUSD',   'timeframe': '1h', 'leverage': 5},
    {'symbol': 'SKYAIUSD',  'timeframe': '1h', 'leverage': 5},
    {'symbol': 'RIVERUSD',  'timeframe': '1h', 'leverage': 5},
    {'symbol': 'BEATUSD',   'timeframe': '1h', 'leverage': 5},
    {'symbol': 'HUSD',      'timeframe': '2h', 'leverage': 5},
    {'symbol': 'EVAAUSD',   'timeframe': '2h', 'leverage': 5},
    {'symbol': 'ZECUSD',    'timeframe': '2h', 'leverage': 5},
    {'symbol': 'PIUSD',     'timeframe': '2h', 'leverage': 5},
    {'symbol': 'DEEPUSD',   'timeframe': '4h', 'leverage': 5},
]

def run_coin(symbol, tf, leverage=5):
    sub = tf_subfolders.get(tf)
    csv_path = data_root / sub / f'{symbol}_{tf}.csv'
    if not csv_path.exists():
        return None, None
    loader = DataLoader(str(csv_path.parent))
    df = loader.load_data(csv_path)
    now_ts = int(time.time())
    one_year_ago_ts = now_ts - (365 * 24 * 3600)
    df = df[df['time'] >= one_year_ago_ts].reset_index(drop=True)
    if len(df) < 50:
        return None, None
    df = apply_heikin_ashi(df)

    strat = DonchianChannelStrategy()
    strat.timeframe = tf
    if hasattr(strat, '_update_bars_per_day'):
        strat._update_bars_per_day(tf)
    strat.leverage = leverage

    cfg = get_config()
    orig = cfg.backtesting.initial_capital
    cfg.backtesting.initial_capital = 1000.0

    engine = BacktestEngine(strat, symbol, tf, 'donchian_channel', leverage=leverage)
    engine.initial_capital = 1000.0
    engine.equity = 1000.0
    trades, eq_df = engine.run(df)
    cfg.backtesting.initial_capital = orig
    
    m = calculate_metrics(f'{symbol}_{tf}', 1000.0, engine.equity, trades, eq_df, df)
    return m, trades

# Pre-run all coins
print('Running base coins...')
base_trades = {}
base_metrics = {}
for c in base_coins:
    sym = c['symbol']
    tf = c['timeframe']
    m, tr = run_coin(sym, tf, c['leverage'])
    if m:
        base_metrics[sym] = m
        base_trades[sym] = tr
        print(f"  {sym} ({tf}): PnL=${m.get('Net Profit', 0):.2f}, WR={m.get('Win Rate %', 0):.1f}%, PF={m.get('Profit Factor', 0):.2f}")

# Pre-run candidate coins
candidates = [
    ('NVDAXUSD', '1h'), ('NVDAXUSD', '2h'), ('NVDAXUSD', '4h'), ('NVDAXUSD', '6h'),
    ('SNDKBUSD', '1h'), ('SNDKBUSD', '2h'), ('SNDKBUSD', '4h'), ('SNDKBUSD', '6h'),
]
cand_trades = {}
cand_metrics = {}
print('\nRunning candidates...')
for sym, tf in candidates:
    m, tr = run_coin(sym, tf, 5)
    if m:
        key = f'{sym}_{tf}'
        cand_metrics[key] = m
        cand_trades[key] = tr
        print(f"  {key}: PnL=${m.get('Net Profit', 0):.2f}, WR={m.get('Win Rate %', 0):.1f}%, PF={m.get('Profit Factor', 0):.2f}, Trades={len(tr)}")

# Portfolio combinations
def eval_portfolio(trades_dict, label):
    all_tr = []
    for sym, tr_list in trades_dict.items():
        for t in tr_list:
            t_copy = dict(t)
            t_copy['coin'] = sym
            all_tr.append(t_copy)
    
    # Sort trades by exit time
    # 'Exit Time' format: '26-02-26 00:30' (DD-MM-YY HH:MM)
    def parse_time(t_str):
        try:
            return time.mktime(time.strptime(t_str, '%d-%m-%y %H:%M'))
        except:
            return 0
    all_tr.sort(key=lambda x: parse_time(x.get('Exit Time', '')))
    
    pnl_total = sum(t.get('Profit/Loss', 0) for t in all_tr)
    wins = [t for t in all_tr if t.get('Profit/Loss', 0) > 0]
    losses = [t for t in all_tr if t.get('Profit/Loss', 0) < 0]
    wr = len(wins) / len(all_tr) * 100 if all_tr else 0
    gross_win = sum(t.get('Profit/Loss', 0) for t in wins)
    gross_loss = abs(sum(t.get('Profit/Loss', 0) for t in losses))
    pf = gross_win / gross_loss if gross_loss > 0 else 999
    
    # Combined equity series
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
        'Portfolio': label,
        'Coins': len(trades_dict),
        'Trades': len(all_tr),
        'Net PnL ($)': round(pnl_total, 2),
        'Return %': round((pnl_total / 1000.0) * 100, 2),
        'Win Rate %': round(wr, 1),
        'Profit Factor': round(pf, 2),
        'Max DD %': round(max_dd, 2),
    }

portfolio_results = []
portfolio_results.append(eval_portfolio(base_trades, 'Base Portfolio (Current 10 coins)'))

# Test Base + NVDA options
for tf in ['1h', '2h', '4h', '6h']:
    k = f'NVDAXUSD_{tf}'
    if k in cand_trades:
        d = dict(base_trades)
        d[k] = cand_trades[k]
        portfolio_results.append(eval_portfolio(d, f'Base + NVDAXUSD ({tf})'))

# Test Base + SNDK options
for tf in ['1h', '2h', '4h', '6h']:
    k = f'SNDKBUSD_{tf}'
    if k in cand_trades:
        d = dict(base_trades)
        d[k] = cand_trades[k]
        portfolio_results.append(eval_portfolio(d, f'Base + SNDKBUSD ({tf})'))

# Test Base + combinations of both
combos = [
    ('NVDAXUSD_4h', 'SNDKBUSD_1h'),
    ('NVDAXUSD_4h', 'SNDKBUSD_4h'),
    ('NVDAXUSD_6h', 'SNDKBUSD_1h'),
    ('NVDAXUSD_6h', 'SNDKBUSD_4h'),
    ('NVDAXUSD_1h', 'SNDKBUSD_1h'),
]
for n_key, s_key in combos:
    if n_key in cand_trades and s_key in cand_trades:
        d = dict(base_trades)
        d[n_key] = cand_trades[n_key]
        d[s_key] = cand_trades[s_key]
        portfolio_results.append(eval_portfolio(d, f'Base + {n_key} + {s_key}'))

print('\n' + '='*85)
print('PORTFOLIO IMPACT COMPARISON')
print('='*85)
pdf = pd.DataFrame(portfolio_results)
print(pdf.to_string(index=False))
