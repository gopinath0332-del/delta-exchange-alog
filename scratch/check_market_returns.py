import pandas as pd

df = pd.read_csv(r"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H\BTCUSD_4h.csv")
p_start = df['close'].iloc[0]
p_max = df['close'].max()
p_min = df['close'].min()
p_end = df['close'].iloc[-1]
print(f"BTC Start: {p_start}, Max: {p_max}, Min: {p_min}, End: {p_end}, Return: {(p_end/p_start - 1)*100:.1f}%")

for sym in ["ETHUSD", "SOLUSD", "DOGEUSD", "ADAUSD"]:
    try:
        d = pd.read_csv(rf"D:\Workspace\crypto-backtest-data\Futures\delta_crypto_data_4H\{sym}_4h.csv")
        s = d['close'].iloc[0]
        e = d['close'].iloc[-1]
        print(f"{sym} Start: {s:.4f}, End: {e:.4f}, Return: {(e/s - 1)*100:.1f}%")
    except Exception as ex:
        print(sym, ex)
