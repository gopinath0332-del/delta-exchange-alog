# Short-only RSI 14 + EMA 200, all coins, 1h / 2h / 4h (2026-12-26)

Verdict: **no proven edge.** Script: `short_rsi_ema200_test.py`. Full tables: `reports/short_rsi_ema200/` (not in git).

Rule: short when a candle closes below EMA 200 with RSI below 30; close when a candle closes above EMA 200
with RSI above 70 (both together). No stop. $1,000 short per trade, no leverage, no reinvesting; 0.05% fee and
0.10% slippage per side, actual funding. Open trades are valued at the last price.

| Delta, April 2024 to 25 December 2026 | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Coins / trades | 289 / 11,178 | 288 / 5,212 | 276 / 2,430 |
| Average coin | +8.5% | +15.2% | +29.1% |
| Median coin | +1.0% | +11.5% | +22.3% |
| One short held all along, average coin | +51.6% | +50.2% | +48.5% |
| Average trade after costs (t) | +0.22% (0.3) | +0.84% (0.6) | +3.30% (1.3) |
| Rule minus random start, before costs (t) | -0.30% (-0.5) | -0.53% (-0.4) | +0.43% (0.2) |
| Trades where price rose 20% or more | 3% | 9% | 19% |

| Binance, 2020 to 2024 | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Coins / trades | 386 / 20,179 | 374 / 10,290 | 356 / 5,237 |
| Average coin | -17.4% | -10.8% | -12.7% |
| Average trade after costs (t) | -0.33% (-0.5) | -0.39% (-0.3) | -0.86% (-0.4) |
| Rule minus random start, before costs (t) | +0.93% (1.2) | +1.97% (1.4) | +3.74% (1.4) |

- The Delta profit comes from falling coins, not from the entry signal.
- Winners do not repeat: the best 15 coins of the first half made +135.8% there and -1.0% in the second half
  (all qualifying rows: +1.7%, then +13.1%). Rank correlation of the halves is -0.02 on every timeframe.
- Largest rise against a trade: EVAA 1h, +314%.

## Top 15 (hindsight; best timeframe per coin)

Coins still trading, at least 5 closed trades, $25,000 average daily volume over the last 90 days (203 qualify).

| Coin | Best timeframe | 1h | 2h | 4h | Closed trades (wins) | Largest fall | Days tested | Largest trade at 5% of volume |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| SAGA | 1h | +267% | +191% | +158% | 55 (28) | 86% | 800 | $321 |
| XAI | 1h | +227% | +195% | +163% | 61 (29) | 70% | 945 | $91 |
| PI | 1h | +225% | +158% | +110% | 43 (25) | 32% | 665 | $119 |
| BLUR | 4h | +189% | +147% | +210% | 11 (7) | 39% | 863 | $1,000 fits |
| BERA | 4h | +89% | +131% | +196% | 9 (6) | 74% | 653 | $1,000 fits |
| POPCAT | 4h | +65% | +97% | +186% | 9 (6) | 51% | 737 | $292 |
| MOVE | 4h | +182% | +154% | +182% | 9 (6) | 45% | 681 | $796 |
| EIGEN | 2h | +164% | +172% | +107% | 25 (14) | 76% | 792 | $423 |
| GRIFFAIN | 4h | +38% | +95% | +167% | 9 (7) | 52% | 669 | $1,000 fits |
| SIREN | 1h | +161% | +149% | +118% | 11 (5) | 47% | 247 | $1,000 fits |
| PENGU | 2h | +74% | +159% | +106% | 23 (12) | 67% | 698 | $145 |
| BEAT | 1h | +153% | +50% | -138% | 20 (12) | 104% | 346 | $1,000 fits |
| S | 4h | +96% | +73% | +150% | 9 (5) | 46% | 667 | $1,000 fits |
| RAVE | 1h | +143% | +149% | +108% | 12 (8) | 36% | 247 | $201 |
| PIPPIN | 1h | +141% | -19% | +39% | 30 (14) | 68% | 381 | $778 |

Largest fall is in % of the $1,000 position, open trades included.
RAVE 2h is higher than its 1h, but has fewer than 5 closed trades.

- Totals are not per year, and the coins have very different histories (see days tested).
- At 5x this list does not carry over: 14 of the 15 coins (all but PI) had a trade where price rose 20% or more,
  roughly a liquidation; 25 of 344 trades. BEAT lost more than the whole position even without leverage.
- The project's 5%-of-volume size limit was not applied. Nine of the 15 are too thin for $1,000 under it (last column,
  from the last 90 days' volume), so 0.10% slippage is optimistic for them.
- Without their two best trades, BEAT made +3% and SIREN +11%.
- The first-half picks had a second-half median of +10.5%, against +15.8% for all qualifying rows.
