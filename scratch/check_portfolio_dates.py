from pathlib import Path
import pandas as pd
from datetime import datetime, timezone
import sys
sys.path.insert(0, str(Path(__file__).parent.parent))
from backtest.data_loader import DataLoader

data_root = Path(r'D:\Workspace\crypto-backtest-data\Futures')

coins = [
    ('PIPPINUSD', '1h'), ('BANKUSD', '1h'), ('SKYAIUSD', '1h'), ('RIVERUSD', '1h'), ('BEATUSD', '1h'), ('SNDKBUSD', '1h'),
    ('HUSD', '2h'), ('EVAAUSD', '2h'), ('ZECUSD', '2h'), ('PIUSD', '2h'),
    ('DEEPUSD', '4h'), ('NVDAXUSD', '4h'),
]

for sym, tf in coins:
    sub = f'delta_crypto_data_{tf.upper()}'
    p = data_root / sub / f'{sym}_{tf}.csv'
    if not p.exists():
        print(f'{sym:<10} ({tf}): NOT FOUND at {p}')
        continue
    loader = DataLoader(str(p.parent))
    df = loader.load_data(p)
    t_start = datetime.fromtimestamp(df['time'].iloc[0], timezone.utc)
    t_end = datetime.fromtimestamp(df['time'].iloc[-1], timezone.utc)
    bars_2026 = len(df[df['time'] >= 1767225600])
    print(f'{sym:<10} ({tf}): from {t_start.strftime("%Y-%m-%d %H:%M")} to {t_end.strftime("%Y-%m-%d %H:%M")} | total={len(df)} | 2026 bars={bars_2026}')
