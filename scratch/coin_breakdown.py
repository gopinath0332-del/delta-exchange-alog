import sys, logging
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))
from core.logger import setup_logging
setup_logging(log_level="CRITICAL")
logging.disable(logging.CRITICAL)
from backtest.engine import BacktestEngine
from backtest.data_loader import DataLoader
from backtest.candle_transform import apply_heikin_ashi
from strategies.donchian_strategy import DonchianChannelStrategy
from backtest.metrics import calculate_metrics

data_root = Path(r'D:\Workspace\crypto-backtest-data\Futures')

configs = [
    ('NVDAXUSD', '4h'),
    ('NVDAXUSD', '6h'),
    ('SNDKBUSD', '1h'),
    ('SNDKBUSD', '4h'),
]

for sym, tf in configs:
    sub = f'delta_crypto_data_{tf.upper()}'
    csv_path = data_root / sub / f'{sym}_{tf}.csv'
    df = apply_heikin_ashi(DataLoader(str(csv_path.parent)).load_data(csv_path))
    s = DonchianChannelStrategy()
    s.timeframe = tf
    s._update_bars_per_day(tf)
    s.leverage = 5
    e = BacktestEngine(s, sym, tf, 'donchian_channel', leverage=5)
    trades, eq = e.run(df)
    m = calculate_metrics(f'{sym}_{tf}', 1000.0, e.equity, trades, eq, df)
    
    longs = [t for t in trades if t.get('Position Type') == 'LONG']
    shorts = [t for t in trades if t.get('Position Type') == 'SHORT']
    long_pnl = sum(t.get('Profit/Loss', 0) for t in longs)
    short_pnl = sum(t.get('Profit/Loss', 0) for t in shorts)
    long_wr = len([t for t in longs if t.get('Profit/Loss', 0) > 0]) / len(longs) * 100 if longs else 0
    short_wr = len([t for t in shorts if t.get('Profit/Loss', 0) > 0]) / len(shorts) * 100 if shorts else 0

    out_str = f"""=== {sym} ({tf}) ===
  Total Trades: {len(trades)}
  Net PnL: ${sum(t.get('Profit/Loss', 0) for t in trades):.2f}
  Win Rate: {m.get('Win Rate %', 0):.1f}% (Long WR: {long_wr:.1f}%, Short WR: {short_wr:.1f}%)
  Profit Factor: {m.get('Profit Factor', 0):.2f}
  Long PnL: ${long_pnl:.2f} ({len(longs)} trades) | Short PnL: ${short_pnl:.2f} ({len(shorts)} trades)
  Sharpe: {m.get('Sharpe Ratio', 0):.2f}
  Max DD: {m.get('Max Drawdown %', 0):.2f}%
"""
    print(out_str)
    with open('scratch/coin_breakdown_results.txt', 'a') as f:
        f.write(out_str + '\n')
