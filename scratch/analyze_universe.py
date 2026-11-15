import os
import glob
import pandas as pd
import numpy as np

p4 = r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H"
files = glob.glob(os.path.join(p4, "*.csv"))

stats = []
for f in files:
    sym = os.path.basename(f).replace("_4h.csv", "")
    df = pd.read_csv(f)
    n = len(df)
    if n > 0:
        first_date = df['date'].iloc[0]
        last_date = df['date'].iloc[-1]
        vol_mean = df['volume'].tail(100).mean() if 'volume' in df.columns else 0
        stats.append({"symbol": sym, "bars": n, "start": first_date, "end": last_date, "recent_avg_vol": vol_mean})

df_stats = pd.DataFrame(stats)
print(f"Total coins analyzed: {len(df_stats)}")
print(f"Coins with >= 1000 bars (>= 160 days): {len(df_stats[df_stats['bars'] >= 1000])}")
print(f"Coins with >= 2500 bars (>= 400 days): {len(df_stats[df_stats['bars'] >= 2500])}")
print(df_stats.describe())
