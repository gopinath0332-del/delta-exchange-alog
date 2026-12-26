# RSI 30/70 reversal, all Delta coins, 1h / 2h / 4h (2026-12-26)

Verdict: **rejected. The published rule loses on 1h, 2h and 4h, even before costs.** Script: `rsi_reversal_test.py`.
Full tables: `reports/rsi_reversal/` (not in git).

Buy at the first close with RSI 14 below 30, sell at the first close above 70. Defaults from
github.com/Open-Trader/opentrader, not tuned. $1,000 per trade, 1x, not reinvested. 0.05% fee and 0.10% slippage per
side, actual funding, fills at the next open. Delta history from January 2024 to 25 December 2026, delisted coins
included. Rules, versions and pass marks were fixed before the first run.

## The published rule: long only, no stop (gives the verdict)

| Average trade after costs, unless stated | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 1. Before / from 1 July 2025 | -1.25% / -0.53% | -1.22% / -0.81% | -0.27% / -3.35% |
| 2. All trades (t, needs 3.66) | -0.71% (-1.24) | -0.92% (-0.83) | -2.44% (-1.09) |
| 3. Minus shifted signals, before / from | -0.69% / +0.50% | -0.79% / +1.06% | -1.47% / +0.51% |
| 4. Without the best 3 coins | -0.77% | -1.00% | -2.61% |
| 5. Closed trades only, total | -$85,690 | -$47,073 | -$34,053 |
| Marks met | none | none | none |
| Trades (coins) | 12,916 (289) | 6,009 (288) | 2,806 (276) |
| Before fees, slippage and funding | -0.58% | -0.98% | -2.85% |
| Winning trades | 58% | 56% | 55% |
| Average win / loss | +6.34% / -10.44% | +9.56% / -14.27% | +12.94% / -21.26% |
| Worst trade | -97% | -97% | -99.9% |
| Coins that made money | 32% | 37% | 32% |
| Total of all coins | -$91,637 | -$55,147 | -$68,602 |

Shifted signals: the same signals moved by a random time, 20 times per coin, same exits and costs.

## Other versions, same pass marks: none passes

| Average trade after costs (t) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Long only, 5% stop | -0.52% (-1.97) | -0.80% (-2.22) | -1.19% (-2.09) |
| Long and short, no stop | -0.06% (-0.20) | +0.43% (0.64) | -0.03% (-0.02) |
| Long and short, 5% stop | -0.22% (-1.95) | -0.12% (-0.64) | -0.38% (-1.19) |

- The 5% stop closes 56-82% of trades: a coin with RSI below 30 usually keeps moving.
- Shorts are above zero (2h no stop +1.78%, t 1.30) in a market where the average coin fell about 50%. Not proven, and
  not provably better than shorts at random times.
- Without a stop, 47 to 51 trades per timeframe lose more than the whole stake (MOODENG 4h short: -639%).

## BTC and the live coins

| Sum of $1,000 trades | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| BTC, published rule (trades) | -$348 (99) | -$47 (54) | -$271 (25) |
| BTC, long and short, 5% stop | -$1,044 (198) | +$76 (107) | -$20 (51) |
| Ten live coins, published rule | -$10,941 (363) | -$5,893 (188) | -$2,327 (100) |
| Ten live coins, long and short, 5% stop | -$4,718 (729) | -$4,744 (379) | -$2,419 (202) |

## Do the best coins repeat?

Best 15 picked with only what was known on 1 July 2025 (at least 5 closed trades, later delisted coins included),
average per coin, before then after:

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Published rule | +73.7% / -20.6% | +59.5% / -30.6% | +56.9% / -38.1% |
| Long only, 5% stop | +32.4% / -5.5% | +36.9% / -2.9% | +19.3% / -5.6% |
| Long and short, no stop | +134.6% / +127.6% | +125.5% / +34.9% | +116.1% / +28.7% |
| Long and short, 5% stop | +62.4% / -11.5% | +62.2% / +19.1% | +54.6% / -8.5% |

One of these 12 repeats: long and short without a stop on 1h (13 of 15 coins made money after, all eligible coins
averaged +32.1%, none of 3,000 random picks of 15 did as well). It is not usable: it needs positions with no stop, it
disappears with the 5% stop, rank correlation over all coins is only 0.14, and it was seen after the fact as the best of 12.

## Checks

- Self-check on made-up candles: signals match the repo's own logic, future candles never change past signals.
- A second program, written separately (own RSI, own fills, same data loader), gave identical trades on all 853 coin and
  timeframe combinations in all four versions.

## Limits

- Earlier tests used this data, so it is not unseen. These are roughly variants 292 to 303 on it.
- Real results would be worse: $1,000 is above 5% of average candle volume on 57-81% of trades.
- No leverage, margin limit, liquidation or shared wallet. The repo trades spot; funding is charged here because Delta is futures.
