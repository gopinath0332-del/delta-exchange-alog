#!/usr/bin/env python3
"""ENA 2h and SUI 4h with the live ema_supertrend strategy beside the other live strategies in one $1,000 wallet.

Entries from 25 December 2025 to 25 December 2026 (most live coins have no earlier data). Costs, funding, sizes and the 5% of
volume limit as in adaptive_rsi_portfolio.py. ENA at 2x, SUI at 1x, at most 7% of the wallet as margin.
LIMITS  All coins, ENA and SUI included, were picked after seeing these results, so nothing here is unseen. The engine knows no
        liquidation, and its 80% limit on total margin does not exist in the live bot. SUI's worst trade (2025) is before the period.

Run from the repo root (backtest only, no .env, no network):  venv/bin/python scratch/ema_supertrend_portfolio.py
"""

import sys

sys.path.insert(0, "scratch")
from adaptive_rsi_portfolio import CANDLES, END, SPLIT, START, costs_of, label, simulate, vvv_batch  # sets UTC, no .env

import pandas as pd
import yaml
from concurrent.futures import ProcessPoolExecutor
from loss_pause_test import LIVE, SEC, batch, cut

from strategies.ema_supertrend_strategy import EMASupertrendStrategy

SEC["4h"] = 14400


def mine(coin):
    symbol, tf = coin["symbol"], coin["timeframe"]
    d, step = pd.read_csv(CANDLES / f"{symbol}_1h.csv").drop_duplicates("time").sort_values("time"), SEC[tf]
    how = dict(open="first", high="max", low="min", close="last", volume="sum")
    c = d.groupby(d.time // step * step).agg(how).reset_index()
    s = EMASupertrendStrategy.__new__(EMASupertrendStrategy)
    s.load_state = lambda: {}  # a backtest must not read or write the live bot's saved state
    s.__init__(symbol)
    s._suppress_persistence = True
    s.run_backtest(c)
    if s.active_trade:
        s.trades.append({**s.active_trade, "exit_time": label(c.time.iloc[-1]), "exit_price": float(c.close.iloc[-1]), "status": "CLOSED"})
    return dict(symbol=symbol, timeframe=tf, leverage=coin["leverage"], enable_partial_tp=True, stop_loss_pct=None,
                raw_trades=s.trades, market_costs=costs_of(symbol, c))  # fmt: skip


def main():
    coins = yaml.safe_load(open("config/settings.yaml"))["multi_coin"]["ema_supertrend"]["symbols"]
    with ProcessPoolExecutor(8) as pool:
        live = list(pool.map(batch, LIVE)) + [vvv_batch()]
    new = [mine(c) for c in coins]
    for name, a, b in (("12 months", START, END), ("first half", START, SPLIT), ("second half", SPLIT, END)):
        print(name)
        for what, batches in (("live alone", live), ("+ ENA", live + new[:1]), ("+ SUI", live + new[1:]), ("+ ENA and SUI", live + new), ("ENA and SUI only", new)):
            r, rows = simulate([cut(x, a, b) for x in batches])
            own = rows[rows.symbol.isin([c["symbol"] for c in coins])]
            text = ", ".join(f"{s[:3]} {len(g)} exits ${g.pnl.sum():+.0f}, worst ${g.pnl.min():+.0f}" for s, g in own.groupby("symbol"))
            print(f"  {what:17} {r['return_pct']:+7.1f}%  worst drop {r['max_dd_pct']:4.1f}%  entries {r['total_entries']}, skipped for margin {r['skipped_entries']}, thin {r['volume_skipped_entries']}, "
                  f"cut for volume {r['volume_capped_entries']}, most margin ${r['max_locked_margin']:,.0f}  {text}")  # fmt: skip


if __name__ == "__main__":
    main()
