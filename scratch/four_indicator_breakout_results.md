# Four-indicator breakout (Supertrend, RSI, Bollinger, pivots), all coins, 1h / 2h / 4h (2026-12-26)

Verdict: **no proven edge on 1h, 2h or 4h.** Script: `four_indicator_breakout_test.py`. Full tables: `reports/four_indicator_breakout/` (not in git).

| | t (needs 3.66) | Variants counted | Pass marks met | Result |
| :--- | ---: | ---: | ---: | :--- |
| 1h | -3.28 | about 279 | 0 of 5 | No proven edge; loses money |
| 2h | -0.78 | about 279 | 0 of 5 | No proven edge; loses money |
| 4h | +0.34 | about 279 | 2 of 5 | No proven edge; the small profit could be luck |

Long: Supertrend (10, 3.0) up, RSI 14 above 70, close above R1 and above the upper Bollinger band (20, 2.0). Short: the reverse,
with RSI below 30, S1 and the lower band. Exit when Supertrend flips. One entry per coin per UTC day, no stop.
$1,000 per trade, 1x, no reinvesting; 0.05% fee and 0.10% slippage per side, actual funding. The rules come from
`../nifty-strike-engine` and were not tuned.

## Pass marks (fixed before the first run)

| Average trade after costs, unless stated | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 1. Binance 2020-2024 | -0.30% | +0.16% | +0.98% |
| 1. Delta 2025-2026 | -0.51% | -0.91% | -1.33% |
| 2. All trades together (t) | -0.38% (-3.28) | -0.21% (-0.78) | +0.21% (+0.34) |
| 3. Minus random start, Binance (t) | -0.03% (-0.2) | +0.37% (1.0) | +1.11% (1.4) |
| 3. Minus random start, Delta (t) | -0.24% (-1.7) | -0.70% (-2.3) | -1.38% (-2.3) |
| 4. All, without the best 3 coins | -0.40% | -0.25% | +0.09% |
| 5. Closed trades only, total | -$3,94,843 | -$1,17,254 | +$13,581 |
| Marks met | none | none | 4 and 5 |

- The lower bars of 2.81 (10 variants) and 3.29 (50 variants) would give the same verdict.
- About 51 of the variants are in the scratch results, 225 are momentum-rotation settings on the same Delta files, 3 are these.

## Results by exchange

| | Binance 1h | Binance 2h | Binance 4h | Delta 1h | Delta 2h | Delta 4h |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Coins with trades | 386 | 369 | 353 | 287 | 286 | 272 |
| Trades | 63,428 | 32,357 | 16,091 | 36,884 | 17,398 | 8,003 |
| Average trade, longs | -0.25% | +0.40% | +2.27% | -0.47% | -0.82% | -1.20% |
| Average trade, shorts | -0.36% | -0.09% | -0.37% | -0.56% | -0.99% | -1.45% |
| Winning trades | 33% | 35% | 38% | 31% | 31% | 33% |
| Average win / loss | +8.21% / -4.55% | +11.87% / -6.26% | +17.29% / -9.00% | +6.39% / -3.55% | +9.32% / -5.44% | +12.64% / -8.15% |
| Median days held | 1.5 | 3.0 | 6.3 | 0.8 | 1.8 | 4.2 |
| Coins that made money | 32% | 51% | 56% | 17% | 23% | 26% |
| Total, closed trades | -$2,03,134 | +$43,349 | +$1,25,821 | -$1,91,708 | -$1,60,602 | -$1,12,240 |
| Total, trades still open (number) | +$10,304 (123) | +$9,692 (87) | +$31,652 (196) | +$1,770 (59) | +$2,876 (87) | +$5,768 (67) |
| Largest fall of the running total | $2,32,480 | $1,03,482 | $1,03,378 | $2,04,221 | $1,80,032 | $1,24,693 |
| Most positions open at once | 316 | 302 | 293 | 207 | 196 | 194 |

Largest fall: from the highest to the lowest later value of the total of all coins at $1,000 a trade, open trades included, daily closes.

## Average trade after costs by entry year

| | 2020 | 2021 | 2022 | 2023 | 2024 | 2025 | 2026 |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 1h longs | -0.17% | -0.07% | -0.93% | -0.04% | -0.18% | -0.54% | -0.43% |
| 1h shorts | -0.43% | -1.54% | +0.93% | -1.21% | -0.03% | -0.38% | -0.66% |
| 2h longs | +1.05% | +1.26% | -1.90% | +0.56% | +0.85% | -1.04% | -0.68% |
| 2h shorts | -0.61% | -1.94% | +1.67% | -1.00% | +0.23% | -1.09% | -0.92% |
| 4h longs | +2.64% | +6.43% | -3.42% | +2.13% | +2.78% | -0.91% | -1.37% |
| 4h shorts | -3.36% | -3.62% | +2.97% | -0.54% | -0.72% | -2.79% | -0.43% |

2020 to 2024 is Binance, 2025 and 2026 are Delta. Longs on 2h and 4h made money in every Binance year except 2022.
On Delta both sides lost in both years on every timeframe.

## Is it the signal or the costs? Both

| Average trade, no fee or slippage, no funding (t) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Binance | +0.02% (0.1) | +0.55% (1.4) | +1.50% (1.6) |
| Delta | -0.21% (-1.5) | -0.57% (-1.9) | -0.94% (-1.6) |
| All | -0.06% (-0.5) | +0.16% (0.6) | +0.69% (1.1) |

No timeframe has a proven edge even before costs. On 1h most of the loss is costs. On Delta 2h and 4h most of the loss is
there before costs, though that is not proven either (t -1.9 and -1.6).

## Do the other three indicators add anything? Not provably

Control: enter on every Supertrend flip, same exit, daily limit and costs.

| Four indicators against flip alone (t of the difference) | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Binance | -0.30% against -0.46% (1.2) | +0.16% against -0.16% (1.3) | +0.98% against +0.59% (0.7) |
| Delta | -0.51% against -0.44% (-0.8) | -0.91% against -0.46% (-1.9) | -1.33% against -0.66% (-1.5) |
| All | -0.38% against -0.45% (0.8) | -0.21% against -0.28% (0.4) | +0.21% against +0.11% (0.3) |

They helped a little on Binance and hurt on Delta; neither is proven. They do cut the number of trades by more than half.

## Risk and size

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Trades that moved 20% or more against entry | 0.6% | 1.9% | 6.1% |
| Largest move against a long / a short | 92% / 239% | 89% / 166% | 89% / 175% |
| $1,000 is above 5% of average candle volume, Binance | 0% | 0% | 0% |
| $1,000 is above 5% of average candle volume, Delta | 84% | 74% | 58% |
| Delta average trade where $1,000 fits | -0.25% | -0.55% | -1.37% |

- A 20% move is roughly a liquidation at 5x. The Nifty version buys options, so its loss is capped at the premium. Here
  one short in EVAA (1h, July 2026) lost 229% of its position.
- Average volume is that of the 20 candles up to the signal, as in the project's own size limit.

## Checks

- Self-check on made-up candles: pivots use only the previous full UTC day, changed future candles never change past signals
  on any timeframe, the daily limit holds, and one long and one short match a hand calculation with costs and funding.
- A separate candle-by-candle program using the Nifty project's own indicator code gave the same trades and the same
  profit on all 39 combinations tried (13 coins, 3 timeframes), including coins with holes, crashes and bad candles.
- The ten best and ten worst trades of each timeframe were looked at: no obvious bad price found.
- `strategies/rsi_supertrend_strategy.py` imports `core.config`, so its Supertrend was copied, not imported.
- All 106 unit tests pass. No live code or settings were changed.

## Limits

- Earlier tests used this data, so it is not unseen. The two periods do not overlap, but Binance and Delta also differ in
  their coins and years, so the test cannot say which of these makes Delta worse.
- 0.10% slippage is optimistic for most Delta trades, because $1,000 is large for their volume. Real results would be worse.
- Fills are at the signal candle's close. There is no stop, leverage, margin limit or shared wallet.
- 0.11% of Binance and 0.03% of Delta candles follow a day without all 24 hours and could not give a signal.
- 47 Binance coins have a few days missing. A coin with a hole of over a day is run as separate pieces, and trades cut
  off by a hole are among those still open.
- The Delta list includes tokenised stocks and metals, as in the earlier tests.
