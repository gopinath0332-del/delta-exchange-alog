import os
import glob
import pandas as pd

p1 = r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_1H\BTCUSD_1h.csv"
if os.path.exists(p1):
    df = pd.read_csv(p1)
    print(f"1H rows: {len(df)}, start={df.iloc[0]['date']} {df.iloc[0]['time']}, end={df.iloc[-1]['date']} {df.iloc[-1]['time']}")

p4 = r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H\BTCUSD_4h.csv"
if os.path.exists(p4):
    df4 = pd.read_csv(p4)
    print(f"4H rows: {len(df4)}, start={df4.iloc[0]['date']} {df4.iloc[0]['time']}, end={df4.iloc[-1]['date']} {df4.iloc[-1]['time']}")
