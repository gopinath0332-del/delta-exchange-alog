# NEO (trend-switched RSI) on all Delta coins, 1h / 2h / 4h: rejected (2026-12-26)

Rules from `xFFFFF/Gekko-Strategies` (NEO.js, NEO.toml), not tuned, tested with [neo_test.py](neo_test.py). It had the best median
in that repo's own results. RSI buy and sell levels depend on the trend: SMA 40 below SMA 150 (buy 25, sell 50), a flat or
falling 6-candle change (39, 65), otherwise rising (50, 80). Delta history January 2024 to 25 December 2026, delisted coins
included. $1,000 per trade, 1x, 0.05% fee and 0.10% slippage per side, real funding, fills at the next open. Rules, versions and
pass marks were fixed before the first run.

## The published rule: long only, no stop (gives the verdict)

| Average trade after costs, unless stated | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 1. Before / from 1 July 2025 | -0.99% / -0.56% | -0.86% / -0.14% | +0.23% / +0.20% |
| 2. All trades (t, needs 3.66) | -0.67% (-2.57) | -0.33% (-0.73) | +0.21% (0.21) |
| 3. Minus shifted signals, before / from | -0.53% / -0.04% | -0.41% / +0.57% | +0.28% / +1.40% |
| 4. Without the best 3 coins | -0.71% | -0.39% | +0.06% |
| 5. Closed trades only, total | -$1,65,597 | -$39,023 | +$11,299 |
| Marks met | none | none | all but 2 |
| Trades (coins) | 24,753 (289) | 12,007 (288) | 5,357 (276) |
| Before fees, slippage and funding | -0.42% | -0.12% | +0.30% |
| Winning trades | 44% | 47% | 47% |
| Worst trade | -96% | -97% | -97% |
| Coins that made money | 23% | 41% | 49% |
| Total of all coins | -$1,66,448 | -$39,690 | +$11,063 |

4h is not an edge. A t of 0.21 is what luck gives, the median trade loses 0.77%, and with 4h candles that start one hour later the
average is -0.12%. Trades on candles with enough volume for $1,000 average -0.66%.

Shifted signals: the same signals moved by a random time, 20 times per coin, same exits and costs.

## Other versions, same pass marks: none passes

| Average trade after costs (t) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Long only, 5% stop | -0.70% (-3.71) | -0.58% (-1.88) | -0.71% (-1.73) |
| Long and short, no stop | -0.39% (-2.28) | +0.21% (0.53) | +1.34% (1.80) |
| Long and short, 5% stop | -0.38% (-3.30) | -0.12% (-0.52) | +0.04% (0.10) |

Long and short without a stop on 4h (+$1,44,138) also meets every mark but the second. It is not usable:
- 92% of the profit is shorts, all of it from July 2025 on, while the average coin fell about 50%. The shorts do not provably
  beat shorts at random times (+1.08%, t 0.63).
- It needs positions with no stop: 26 trades lose more than the whole stake, the worst -495%. With the 5% stop it is +0.04%.

## BTC and the live coins

| Sum of $1,000 trades (trades) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| BTC, published rule | -$1,172 (194) | -$455 (103) | +$80 (51) |
| BTC, long and short, 5% stop | -$2,413 (389) | -$1,563 (207) | -$149 (103) |
| Ten live coins, published rule | -$4,839 (758) | -$6,449 (368) | +$845 (171) |
| Ten live coins, long and short, 5% stop | -$8,895 (1,518) | +$1,789 (737) | +$50 (343) |

The gains are one or two coins: published 4h is WLD (+$1,759) and the other nine lose $914; long and short 2h is HUSD (+$1,654) and
the other nine make $136.

## Do the best coins repeat?

Published rule, best 15 known on 1 July 2025 (at least 5 closed trades, later delisted coins included), average per coin before
then after: 1h +53% then -35%, 2h +60% then -10%, 4h +79% then -16%. No.

## Checks

- Self-check: signals match the repo's own if/else on made-up candles; future candles never change past signals.
- A second program (own RSI, averages and fills; same data loader and candle builder) gave identical trades on all but one of 853
  coin and timeframe combinations in all four versions. The exception, ARB 1h, is one candle where the two averages are exactly
  equal and rounding decides.

## Limits

- The repo used 10-minute candles on spot; Delta history here starts at 1h, so the original timeframe is not tested.
- Earlier tests used this data. These are about variants 320 to 331 on it.
- $1,000 is above 5% of average candle volume on 50-75% of the published rule's trades, so real fills would be worse.
- No leverage, margin limit, liquidation or shared wallet.
