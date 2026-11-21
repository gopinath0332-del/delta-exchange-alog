import time
import sys
from datetime import datetime, timezone
import pandas as pd
from pathlib import Path

# Add project root to path
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from api.rest_client import DeltaRestClient
from core.config import get_config

def main():
    client = DeltaRestClient(get_config())
    symbol = 'OILUSD'
    launch_ts = int(datetime(2026, 9, 30, tzinfo=timezone.utc).timestamp())
    now_ts = int(time.time())

    resolutions = ['1h', '2h', '4h', '6h']
    for res in resolutions:
        print(f"Fetching {symbol} for {res}...")
        candles = client.get_historical_candles(symbol, resolution=res, start=launch_ts, end=now_ts)
        print(f"{res}: fetched {len(candles)} candles")
        if not candles:
            continue
        # deduplicate and sort ascending by time
        df = pd.DataFrame(candles).drop_duplicates(subset=['time']).sort_values('time').reset_index(drop=True)
        dt = pd.to_datetime(df['time'], unit='s', utc=True)
        df['date'] = dt.dt.strftime('%d/%m/%Y')
        df['time_str'] = dt.dt.strftime('%H:%M:%S')
        df['symbol'] = symbol
        df['resolution'] = res
        out_df = pd.DataFrame({
            'date': df['date'],
            'time': df['time_str'],
            'symbol': df['symbol'],
            'resolution': df['resolution'],
            'open': df['open'],
            'high': df['high'],
            'low': df['low'],
            'close': df['close'],
            'volume': df['volume'],
        })
        
        # Save to data/historical
        p1 = Path(f'data/historical/{res}')
        p1.mkdir(parents=True, exist_ok=True)
        csv1 = p1 / f"{symbol}_{res}.csv"
        out_df.to_csv(csv1, index=False)
        
        # Save to D:/Workspace/crypto-backtest-data/Futures
        tf_upper = res.upper()
        p2 = Path(f'D:/Workspace/crypto-backtest-data/Futures/delta_crypto_data_{tf_upper}')
        if p2.exists():
            csv2 = p2 / f"{symbol}_{res}.csv"
            out_df.to_csv(csv2, index=False)
            
        print(f"Saved {symbol}_{res}.csv ({len(out_df)} bars, from {out_df['date'].iloc[0]} to {out_df['date'].iloc[-1]})")

if __name__ == "__main__":
    main()
