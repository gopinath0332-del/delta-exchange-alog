#!/usr/bin/env python3
"""OILUSD 1h (2x) beside all live strategies in one $1,000 wallet, entries 30 September to 25 December 2026.

Run from the repo root:  venv/bin/python scratch/ema_supertrend_oil_wallet.py
"""

import sys

sys.path.insert(0, "scratch")
from concurrent.futures import ProcessPoolExecutor

import yaml
from ema_supertrend_portfolio import END, LIVE, batch, cut, mine, simulate, vvv_batch
from loss_pause_test import ts

if __name__ == "__main__":
    coins = yaml.safe_load(open("config/settings.yaml"))["multi_coin"]["ema_supertrend"]["symbols"]
    with ProcessPoolExecutor(8) as pool:
        live = list(pool.map(batch, LIVE))
    live += [vvv_batch()] + [mine(c) for c in coins]
    oil = mine(dict(symbol="OILUSD", timeframe="1h", leverage=2))
    for name, batches in (("live strategies", live), ("+ OILUSD 1h", live + [oil]), ("OILUSD 1h only", [oil])):
        r, rows = simulate([cut(b, ts("2026-09-30"), END) for b in batches])
        own = rows[rows.symbol == "OILUSD"].pnl
        print(f"{name:16} {r['return_pct']:+6.1f}%  worst drop {r['max_dd_pct']:.1f}%  oil {len(own)} exits ${own.sum():+.2f}, worst ${own.min() if len(own) else 0:.2f}, skipped {r['skipped_entries']}")
