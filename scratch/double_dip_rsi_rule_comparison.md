# Double-Dip RSI: entry rules and short filter compared (2026-12-25)

**Answer:** no version makes money. The entry rule hardly matters, and there is no edge before costs either.

Setup: 18 Dec 2025 – 18 Dec 2026, split at 19 Jun 2026. Heikin Ashi signals, market-price fills, 5x,
$1,000 per coin, 1.5% risk, 7% margin cap, 0.05% fee and 0.10% slippage per side, 5% volume limit.
Basket: the 40 coins with a median daily volume of at least $1,00,000 in the 90 days before the test.
Funding: real history where saved, otherwise assumed at 0.01% per 8 hours, paid by longs.

Short filter off, full year:

| Entry rule | BTC 1h | BTC 2h | ETH 1h | ETH 2h | Basket 1h | Basket 2h |
|---|---:|---:|---:|---:|---:|---:|
| Above 70, re-enter at once | -18.7% | -8.1% | -24.7% | -21.9% | -14.2% | -7.9% |
| Above 70, wait for a new candle | -18.7% | -8.9% | -24.5% | -21.5% | -13.7% | -7.1% |
| **Crosses 70 (chosen)** | -18.7% | -8.9% | -24.5% | -21.5% | -14.1% | -7.2% |

Chosen rule, short filter off and on:

| | BTC 1h | BTC 2h | ETH 1h | ETH 2h | Basket 1h | Basket 2h |
|---|---:|---:|---:|---:|---:|---:|
| Off | -18.7% | -8.9% | -24.5% | -21.5% | -14.1% | -7.2% |
| On | -15.6% | -11.2% | -23.3% | -20.7% | -7.6% | -6.6% |

- Basket figures are the average coin return. Chosen rule, filter off: 5% (1h) and 17.5% (2h) of coins made money.
- BTC, ETH and the basket average lose in both halves of the year with every version, except BTC 2h with
  "re-enter at once" in the first half (+1.1%, then -9.2%).
- Without any fees, slippage or funding, the chosen rule averages -1.6% (1h, profit factor 0.97) and +0.2% (2h, 1.00).
- The 25% stop closed 1 of 215 BTC 1h trades and 3 of 205 ETH 1h trades. The trail or the RSI exit comes first.
- Check: driving the live `check_signals` candle by candle gave the same entries and exit types as the
  backtest on the last 3,000 hours of BTC (78 trades), ETH (74) and SOL (71).

Limits: trail and partial fills are at their level, live reacts up to 10 minutes later. "Re-enter at once"
is modelled with one re-entry per candle, live could do more, so its result is flattering.

Script: `scratch/double_dip_rsi_rule_comparison.py`. All rows: `scratch/double_dip_rsi_rule_comparison.csv`.

Figures were refreshed the same day: the first run also counted trades from the 200-candle warm-up.
