# Range trading on 40 liquid coins, fixed rules (2026-12-25)

**Answer:** it fails. It loses after costs in both halves on 1h and 2h, and has no edge before costs.

Rules, fixed before any result was seen: ADX(14) below 20; a candle closes outside the Bollinger Band
(20, 2 std) and the next closes back inside; target the 20-candle average; stop 1.5 x ATR(14); close after
20 candles. Normal candles. If one candle touches both target and stop, the stop counts.

Setup as in `double_dip_rsi_rule_comparison.md`: 18 Dec 2025 – 18 Dec 2026, split at 19 Jun 2026, same 40
coins and costs, $1,000 per coin at 5x. One rule set, no tuning.

| Average return per coin | First half | Second half | Full year | Coins in profit | Profit factor |
|---|---:|---:|---:|---:|---:|
| 1h, after costs | -4.2% | -6.4% | -10.3% | 7.5% | 0.58 |
| 2h, after costs | -3.2% | -3.8% | -6.9% | 10% | 0.64 |
| 1h, no costs | +0.4% | -1.7% | -1.3% | 37.5% | 0.94 |
| 2h, no costs | -0.5% | -1.2% | -1.7% | 22.5% | 0.90 |

After costs, full year: BTC -14.5% (1h), -9.1% (2h); ETH -13.2% (1h), -7.1% (2h).

- 1h: 3,350 target exits averaging +$1.67, 2,547 stops averaging -$3.80. 2h: 1,646 at +$2.85, 1,199 at -$6.19.
- Weekly correlation with the live nine-coin Donchian portfolio: 0.26 (1h), -0.09 (2h). With Donchian on the
  same 40 coins and timeframe: 0.09 (1h), -0.25 (2h).
- In the 20 weeks the live nine lost, range trading lost too on average, on both timeframes.
- Check: a separate calculation from the raw files gave the same entry and exit price for every 1h trade on
  BTC (110), ETH (104), SOL (134) and DOGE (132).

Limits: one year, candle data only (order inside a candle unknown), target fills assumed at the level with
taker costs, funding assumed at 0.01% per 8 hours where no history is saved. The live nine were picked with hindsight.

Script: `scratch/range_strategy_test.py`.
