import os
import pandas as pd
import numpy as np

# Let's inspect Model 2's performance during the Bull Phase vs Bear Phase
# BTC peaked around what date?
df_btc = pd.read_csv(r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H\BTCUSD_4h.csv")
df_btc["datetime"] = pd.to_datetime(df_btc["date"] + " " + df_btc["time"], format="%d/%m/%Y %H:%M:%S")
ath_row = df_btc.loc[df_btc["close"].idxmax()]
print(f"BTC ATH reached on: {ath_row['datetime']} at price ${ath_row['close']}")
