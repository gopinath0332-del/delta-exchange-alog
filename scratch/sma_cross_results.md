# SMA 50/100 cross, all Delta coins, 1h / 2h / 4h (2026-12-26)

Verdict: **no proven edge. It loses on 1h, 2h and 4h.** Script: `sma_cross_test.py`. Full tables: `reports/sma_cross/`
(not in git).

Long when the 50-candle average of the close crosses above the 100-candle one, short when it crosses below. Averages
from github.com/SoftAlgoTrade/TradingStrategies, not tuned. $1,000 per trade, 1x, not reinvested. 0.05% fee and 0.10%
slippage per side, actual funding. Delta history from January 2024 to 25 December 2026, delisted coins included.

Changed from the repo, before the first run:
- Stop 5% from entry. The repo's "50 points" means nothing across coins; 5% is the live bot's cap.
- An opposite cross flips the position. The repo's order size only closes it (tested below as "as coded").
- Fills at the next open, not a limit order at the close.

## Pass marks (fixed before the first run)

| Average trade after costs, unless stated | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 1. Before / from 1 July 2025 | +0.16% / -0.54% | -0.64% / -0.28% | +1.05% / -0.65% |
| 2. All trades (t, needs 3.66) | -0.36% (-1.76) | -0.38% (-1.44) | -0.22% (-0.33) |
| 3. Minus shifted signals, before / from | +0.37% / -0.27% | -0.40% / +0.01% | +1.42% / -0.42% |
| 4. Without the best 3 coins | -0.40% | -0.45% | -0.38% |
| 5. Closed trades only, total | -$1,43,376 | -$76,136 | -$32,757 |
| Marks met | none | none | none |

Shifted signals: the same crosses moved by a random time, 20 times per coin, same exits and costs.

## More numbers

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Trades (coins) | 37,933 (289) | 17,823 (288) | 8,510 (276) |
| Longs / shorts, average trade | -0.64% / -0.07% | -0.82% / +0.06% | -0.83% / +0.39% |
| Average trade before fees, slippage and funding (t) | -0.02% (-0.1) | -0.02% (-0.1) | +0.18% (0.3) |
| Winning trades | 29% | 26% | 21% |
| Average win / loss | +8.96% / -4.20% | +11.95% / -4.70% | +18.31% / -5.03% |
| Trades closed by the stop | 46% | 60% | 72% |
| Coins that made money | 32% | 37% | 34% |
| Average coin: strategy / holding a short | -47% / +52% | -23% / +50% | -7% / +48% |
| Total of all coins | -$1,35,275 | -$67,602 | -$18,897 |
| Largest fall of the running total | $2,09,662 | $94,088 | $80,835 |
| Worst trade | -41% | -50% | -20% |
| $1,000 is above 5% of average candle volume | 79% | 70% | 56% |

- The crosses are no better than the same crosses at random times, so there is nothing to pay the costs with.
- Shorts on 2h and 4h are slightly above zero (t 0.10 and 0.36), about the same as shifted shorts, and far behind just
  holding a short in this falling market.
- The worst trades come from price gaps through the stop (PROVE short, from 0.2485 to an open of 0.3810) and from funding.

## Variants (information only)

| Average trade after costs (t) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| As coded: opposite cross only closes | -0.27% (-1.25) | -0.29% (-1.02) | -0.42% (-0.66) |
| No stop | -0.59% (-2.45) | -0.57% (-1.43) | -0.79% (-0.66) |

## BTC and the live coins

| Sum of $1,000 trades | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| BTC (trades) | -$612 (301) | +$456 (132) | +$920 (58) |
| BTC, t of the average trade | -0.71 | 0.68 | 0.94 |
| BTC without its best 2 trades | -$1,210 | -$221 | -$24 |
| Ten live coins (trades) | +$15,910 (1,117) | +$1,363 (529) | -$1,653 (246) |

The live coins were chosen because they trended, so their 1h profit is hindsight, not proof. It mostly comes from EVAA,
AIOT, H and SKYAI.

## Do the best coins repeat?

Best 15 picked with only what was known on 1 July 2025 (at least 5 closed trades, later delisted coins included):

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Best 15, before | +163.4% | +83.1% | +199.0% |
| Best 15, after: average / median | -72.7% / -64.0% | -3.3% / -4.0% | +16.2% / +27.2% |
| All eligible coins, after | -90.9% | -15.8% | -12.5% |
| Coins of the 15 that made money after | 2 | 6 | 10 |
| Random 15 coins that did at least as well | 22% | 25% | 4% |
| Rank correlation, before and after | 0.15 | 0.03 | 0.08 |

4h is one split, the best of three timeframes and seen afterwards, so it is not proof.

## Checks

- Self-check on made-up candles: flips, stops, gap fills, funding, flat candles, and future candles never change past crosses.
- A second program, written separately with exact decimals, gave identical trades on 135 of 139 coin and timeframe
  combinations. The other 4 differ by one trade each: where the averages touch and part again, the checker closed and
  reopened the same side, while the main script, like the repo, keeps the position.

## Limits

- Earlier tests used this data, so it is not unseen. These are roughly variants 283 to 291 on it.
- Real results would be worse: $1,000 is large for most of these candles.
- No leverage, margin limit, liquidation or shared wallet.
