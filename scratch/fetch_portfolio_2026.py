import requests, time, datetime, os
from pathlib import Path
import pandas as pd

coins = [
    ('PIPPINUSD', '1h'),
    ('BANKUSD',   '1h'),
    ('SKYAIUSD',  '1h'),
    ('RIVERUSD',  '1h'),
    ('BEATUSD',   '1h'),
    ('SNDKBUSD',  '1h'),
    ('HUSD',      '2h'),
    ('EVAAUSD',   '2h'),
    ('ZECUSD',    '2h'),
    ('PIUSD',     '2h'),
    ('DEEPUSD',   '4h'),
    ('NVDAXUSD',  '4h'),
]

res_to_sub = {
    '1h': 'delta_crypto_data_1H',
    '2h': 'delta_crypto_data_2H',
    '4h': 'delta_crypto_data_4H',
    '6h': 'delta_crypto_data_6H',
}

base_futures = Path(r'D:\Workspace\crypto-backtest-data\Futures')
local_dir = Path(r'd:\Workspace\delta-exchange-alog\data\historical')

# 2026-01-01 is 1767225600.
# Warmup buffer from 2025-11-01 (1761955200) gives 60 days of warmup for EMA 200.
start_ts = 1761955200
end_ts = int(time.time())

def fetch_all(sym, tf):
    all_c = []
    curr_end = end_ts
    while True:
        try:
            r = requests.get('https://api.india.delta.exchange/v2/history/candles', params={
                'symbol': sym,
                'resolution': tf,
                'start': start_ts,
                'end': curr_end
            }, timeout=15).json()
            batch = r.get('result', [])
            if not batch:
                break
            all_c.extend(batch)
            if len(batch) < 4000:
                break
            last_t = batch[-1]['time']
            if last_t >= curr_end:
                break
            curr_end = last_t - 1
            time.sleep(0.1)
        except Exception as e:
            print(f'Error fetching {sym} {tf}: {e}')
            break

    seen = set()
    unique = []
    for c in all_c:
        if c['time'] not in seen:
            seen.add(c['time'])
            unique.append(c)
    unique.sort(key=lambda x: x['time'])
    return unique

print('Fetching data for portfolio coins (2026 current year + warmup)...')
for sym, tf in coins:
    candles = fetch_all(sym, tf)
    print(f'{sym:<12} ({tf}): fetched {len(candles)} candles')
    if not candles:
        continue
    
    rows = []
    for c in candles:
        dt = datetime.datetime.fromtimestamp(c['time'], datetime.timezone.utc)
        rows.append({
            'date': dt.strftime('%d/%m/%Y'),
            'time': dt.strftime('%H:%M:%S'),
            'symbol': sym,
            'resolution': tf,
            'open': c['open'],
            'high': c['high'],
            'low': c['low'],
            'close': c['close'],
            'volume': c.get('volume', 0)
        })
    df = pd.DataFrame(rows)
    
    # Save to Futures subfolder
    sub = res_to_sub[tf]
    target_dir = base_futures / sub
    target_dir.mkdir(parents=True, exist_ok=True)
    df.to_csv(target_dir / f'{sym}_{tf}.csv', index=False)
    
    # Save to local historical dir
    local_sub = local_dir / tf
    local_sub.mkdir(parents=True, exist_ok=True)
    df.to_csv(local_sub / f'{sym}_{tf}.csv', index=False)

print('All data fetched and saved successfully.')
