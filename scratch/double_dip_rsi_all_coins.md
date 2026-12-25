# Double-Dip RSI on every coin and timeframe (2026-12-25)

**Answer:** it loses on 1h, 2h and 4h, and past winners do not keep winning. Daily candles on liquid coins made
a small profit, but only from shorts in a falling market.

Setup: 250 coins, 18 Dec 2025 - 18 Dec 2026 (later listings start 34 days after their first candle). Current rules,
short filter off, $1,000 per coin on its own (not a shared wallet), 5x, same sizing, fees, slippage, funding and
5% volume limit as `double_dip_rsi_rule_comparison.md`, whose 240 matching results are reproduced exactly.
Daily candles are built from the 1h files: the only daily file is a price index without volume.

| | 1h | 2h | 4h | 1d |
|---|---:|---:|---:|---:|
| Coins that traded | 237 | 237 | 236 | 219 |
| Trades | 34,217 | 17,906 | 9,694 | 2,023 |
| Average return | -7.2% | -5.0% | -2.2% | +0.1% |
| Median return | -6.1% | -5.1% | -1.9% | -0.2% |
| Coins in profit | 15% | 23% | 36% | 46% |
| Profit factor | 0.77 | 0.81 | 0.88 | 1.04 |
| Profit factor without any costs | 0.94 | 0.94 | 0.99 | 1.12 |
| 40 liquid coins, average | -14.1% | -7.2% | -0.1% | +2.0% |
| 89 other coins with full history, average | -7.7% | -6.9% | -3.4% | -0.3% |
| Listed later, average | -4.2% | -2.6% | -2.1% | -0.3% |

- 13 of 250 coins are too new to test, and some never traded on 4h or 1d. Thin coins sit nearer 0% because the
  volume limit shrinks their trades, so compare profit factors, not returns.
- **Winners do not repeat.** Coins with 5+ trades in both halves that won in the first half averaged -6.2% (1h), -5.6% (2h)
  and -1.4% (4h) in the second. Rank correlation between halves: 0.10, -0.09, 0.08.
- Only HUSD made money in both halves on 1h, 2h and 4h (+24.6%, +23.0%, +16.8%). One in about 170 is what luck can give.
- **Daily, 40 liquid coins:** +1.4% to +2.5% for all six day-start hours tried, profitable in both halves. But shorts
  made +2.0% and longs -0.1%, while the median coin fell 51%. About 10 trades per coin. Not shown to work in a
  rising or flat market.
- The 25% stop closed 8% of trades on 1h, 18% on 2h, 33% on 4h and 72% on 1d: a 5% move is small for a daily candle.

Limits: one year, mostly falling. Funding is assumed for all but 18 coins. Only coins still listed are in the data.

Script: `scratch/double_dip_rsi_all_coins.py`. All rows: `scratch/double_dip_rsi_all_coins.csv` (git-ignored).
