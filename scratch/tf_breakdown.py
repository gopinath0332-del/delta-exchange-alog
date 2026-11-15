import pandas as pd
from pathlib import Path

comp = pd.read_csv("scratch/ema_100_vs_200_by_coin.csv")

tf_groups = comp.groupby('TF').agg({
    'Trades (100)': 'sum',
    'Trades (200)': 'sum',
    'PnL $ (100)': 'sum',
    'PnL $ (200)': 'sum',
    'Diff ($)': 'sum',
}).reset_index()

tf_groups['Diff %'] = round((tf_groups['PnL $ (200)'] - tf_groups['PnL $ (100)']) / tf_groups['PnL $ (100)'] * 100, 2)
print("=== TIMEFRAME GROUP COMPARISON (EMA 100 vs EMA 200) ===")
print(tf_groups.to_string(index=False))
