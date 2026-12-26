# EMA 10/20 cross, long only: BTC and all Delta coins, 1h / 2h / 4h / 1D (2026-12-26)

Evidence summary (the decision is the user's): BTC loses on 1h, 2h and 4h. BTC 1D made a small profit that comes from one trade. All coins together lose
on every timeframe. Script: `ema_cross_test.py`. Full tables: `reports/ema_cross/` (not in git).

Rules: buy when EMA 10 of the close crosses above EMA 20, sell when it crosses back below, never short, no stop. Fills at the next
open. $1,000 per trade, 1x, 0.05% fee and 0.10% slippage per side, actual funding. Delta data from 1 March 2024 (BTC hardly traded
before) to 25 December 2026, delisted coins included. The rules, costs and pass marks were fixed before the first run.

## BTC, 1 June 2024 to 25 December 2026

| | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades | 479 | 231 | 124 | 20 |
| Winning trades | 26% | 26% | 29% | 25% |
| Average trade after costs | -0.25% | -0.26% | -0.31% | +1.45% |
| Average win / loss | +2.45% / -1.19% | +3.58% / -1.64% | +4.48% / -2.27% | +18.89% / -4.36% |
| Total, $1,000 a trade | -$1,196 | -$604 | -$383 | +$290 |
| Before fees, slippage and funding | +$357 | +$206 | +$105 | +$480 |
| Whole account in each trade | -73% | -52% | -39% | +17% |
| Worst fall of that account | -78% | -68% | -62% | -29% |
| Time in the market | 51% | 51% | 49% | 46% |
| 2024 (from June) | +$9 | +$307 | +$312 | +$258 |
| 2025 | -$657 | -$682 | -$210 | -$64 |
| 2026 | -$548 | -$230 | -$484 | +$96 |

Buy and hold, same days: -54% with a worst fall of 80% as a Delta perpetual, because longs paid about 8.7% funding a year.
The price alone: -26%, worst fall 67%.

### Pass marks (halves split at 1 July 2025)

| | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| 1. Profit in both halves | -$175 / -$1,021 no | +$49 / -$653 no | +$298 / -$681 no | +$334 / -$44 no |
| 2. t at least 3.8 | -2.53 no | -1.14 no | -0.73 no | 0.50 no |
| 3. Beats 95% of 1,000 randomly shifted copies | 85% no | 73% no | 66% no | 93% no |
| 4. Profit without the best 2 trades | -$1,511 no | -$1,106 no | -$857 no | -$379 no |
| 5. Beats holding the perpetual, smaller fall | no | yes | yes | yes |

On 1D the trade of 13 October to 24 December 2024 made +45.5%. The other 19 lose $165 in total. Only 5 of 20 won.
Against the price alone, only 1D would meet mark 5.

## All coins

| | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades (coins) | 75,377 (289) | 36,861 (289) | 17,854 (288) | 2,134 (240) |
| Winning trades | 24% | 24% | 23% | 23% |
| Average trade after costs (t) | -0.42% (-3.65) | -0.47% (-2.14) | -0.82% (-1.70) | -1.98% (-0.94) |
| Before all costs (t) | -0.13% (-1.2) | -0.20% (-0.9) | -0.56% (-1.1) | -1.72% (-0.8) |
| Randomly shifted signals | -0.38% | -0.46% | -0.65% | -1.80% |
| Before / from 1 July 2025 | -0.27% / -0.47% | -0.01% / -0.63% | -0.03% / -1.08% | +2.83% / -3.38% |
| 2024 / 2025 / 2026 | -0.16 / -0.43 / -0.46% | +0.30 / -0.65 / -0.51% | +1.29 / -1.15 / -0.99% | +6.88 / -5.11 / -1.69% |
| Coins that made money | 12% | 24% | 25% | 30% |
| Total | -$3,13,813 | -$1,73,342 | -$1,45,865 | -$42,218 |
| Largest fall of the running total | $3,27,104 | $2,10,614 | $1,95,858 | $98,686 |
| Marks met (as in `weighted_vote_test.py`) | none | none | none | none |

Best 15 coins of the first half, then the second half: 1h +64% then -137%, 2h +114% then -86%, 4h +130% then -87%,
1D +147% then -46%. Good coins do not repeat.

### Top 10 coins, each on its best timeframe

Still trading, at least 5 closed trades and $25,000 average daily volume, BTC left out. Picked after the test, so this is hindsight.

| Coin | Timeframe | Trades | Winning | Average trade | Profit | Without best 2 trades |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| EVAA | 1h | 216 | 27% | +4.23% | +$9,171 | +$3,180 |
| BEAT | 2h | 82 | 31% | +6.38% | +$5,299 | -$587 |
| AIN | 2h | 133 | 22% | +3.11% | +$4,173 | -$1,953 |
| H | 2h | 132 | 23% | +2.87% | +$3,788 | +$380 |
| VVV | 4h | 78 | 33% | +4.70% | +$3,713 | +$1,485 |
| HBAR | 1D | 17 | 29% | +20.26% | +$3,444 | -$952 |
| ARIA | 1D | 5 | 20% | +65.72% | +$3,286 | -$440 |
| AKE | 1h | 74 | 21% | +4.38% | +$3,284 | -$170 |
| BTW | 4h | 5 | 40% | +64.67% | +$3,233 | -$270 |
| M | 4h | 66 | 24% | +4.42% | +$2,918 | -$1,861 |

EVAA 1h: t 1.47, beats 96.5% of 1,000 shifted copies, -$728 without its best 5 trades, $6,620 of the profit from October 2026 on.

Large coins on 1D (looked at afterwards, chosen by hand): BTC, ETH, SOL, XRP, DOGE and BNB all made money, $4,754 together over 103
trades. $4,608 of it came before July 2025, and each one loses without its best 2 trades.

The ten live Donchian coins made +$16,643 on 1h, +$24,020 on 2h, +$9,530 on 4h and +$73 on 1D. Not evidence: they are in the
portfolio because they had already trended. EVAA is $9,171 of 1h and $7,874 of 2h.

## With a 5% stop (information only)

BTC: -$1,205, -$664, -$487, +$347. All coins, average trade: -0.41%, -0.45%, -0.60%, -0.85%. No mark met on all coins.

## Checks

- Self-check: crosses match a slow loop; future candles never change past signals; flat candles give no false cross.
- A second program sharing no code gave identical trades on all 39 coin and timeframe pairs tried (10 coins).

## Limits

- Earlier tests used this data, so none of it is truly unseen. These are about variants 428 to 435.
- 1D on BTC is 20 trades: too few to prove or disprove anything.
- $1,000 is above 5% of average candle volume on 82% of 1h trades across all coins (14% on 1D), so real fills would be worse. BTC is fine.
- One period, June 2024 to December 2026, in which BTC fell 26%. No leverage, liquidation or shared wallet.
- `strategies/ema_cross_strategy.py` and `pine/btc-ema-cross.pine` hold the same rule, long and short. Shorts were not tested here.

# EMA 50/100, same rules (2026-12-26, second try, variants 436 to 443)

Evidence summary (the decision is the user's): BTC makes a little on 2h and 4h and loses on 1h and 1D. All coins together lose on every
timeframe. No timeframe meets all marks. Run: `ema_cross_test.py 50/100 [stop]`. Warm-up 200 candles. The BTC 1D averages start from
older Binance daily closes, because Delta's history is too short to settle EMA 100; found and fixed before the run.

| BTC, from 1 June 2024 | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades / winning | 110 / 25% | 41 / 37% | 22 / 27% | 4 / 25% |
| Average trade | -0.69% | +0.88% | +0.81% | -4.46% |
| Total, $1,000 a trade | -$763 | +$362 | +$177 | -$178 |
| Before costs and funding | -$316 | +$611 | +$372 | -$21 |
| Whole account in each trade (worst fall) | -59% (-71%) | +29% (-31%) | +6% (-34%) | -22% (-42%) |
| 2024 / 2025 / 2026 | +174 / -452 / -485 | +330 / -147 / +179 | +301 / -116 / -8 | +37 / -6 / -209 |
| 1. Before / from 1 July 2025 | +$10 / -$773 no | +$419 / -$57 no | +$309 / -$131 no | +$31 / -$209 no |
| 2. t at least 3.8 | -1.49 no | 0.73 no | 0.32 no | -0.44 no |
| 3. Beats 95% of shifted copies | 21% no | 94.7% no | 83% no | 46% no |
| 4. Without the best 2 trades | -$1,219 no | -$167 no | -$449 no | -$396 no |
| 5. Beats holding the perpetual, smaller fall | no | yes | yes | yes |
| With a 5% stop | -$780 | +$280 | +$229 | +$109 |

| All coins | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades (coins) | 14,437 (289) | 6,825 (288) | 2,974 (276) | 278 (194) |
| Winning trades | 23% | 23% | 23% | 11% |
| Average trade (t) | -0.99% (-1.75) | -1.48% (-1.52) | -1.82% (-1.12) | -16.08% (-3.72) |
| Before all costs | -0.74% | -1.24% | -1.57% | -15.75% |
| Randomly shifted signals | -0.63% | -0.89% | -1.36% | -1.70% |
| Before / from 1 July 2025 | -0.42 / -1.19% | -0.88 / -1.70% | +0.57 / -2.68% | -9.50 / -17.22% |
| 2024 / 2025 / 2026 | +1.49 / -1.60 / -1.08% | +2.68 / -3.02 / -1.21% | +2.68 / -3.73 / -1.64% | -7.71 / -17.31 / -16.69% |
| Coins that made money | 22% | 28% | 27% | 9% |
| Total | -$1,42,747 | -$1,01,143 | -$54,188 | -$44,705 |
| Largest fall of the running total | $1,87,529 | $1,48,878 | $1,03,442 | $62,666 |
| Average trade with a 5% stop | -0.65% | -0.63% | -0.62% | -4.16% |

Best 15 of the first half, then the second half: 1h +114% then -46%, 2h +149% then -20%, 4h +161% then -54%, 1D too few.
Live ten: +$12,142, +$8,912, +$2,970, -$3,200 (hindsight).

Top 10 coins, each on its best timeframe, same filters as above (hindsight):

| Coin | Timeframe | Trades | Winning | Average trade | Profit | Without best 2 trades |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| BEAT | 1h | 27 | 39% | +17.51% | +$4,903 | +$173 |
| H | 2h | 15 | 40% | +30.78% | +$4,618 | +$650 |
| VVV | 4h | 18 | 32% | +22.55% | +$4,285 | +$174 |
| ARIA | 2h | 7 | 29% | +57.69% | +$4,038 | -$745 |
| HBAR | 4h | 24 | 25% | +15.53% | +$3,728 | -$989 |
| M | 4h | 14 | 14% | +26.47% | +$3,706 | -$1,547 |
| MOODENG | 4h | 15 | 20% | +20.22% | +$3,034 | -$1,289 |
| EVAA | 1h | 42 | 23% | +6.73% | +$2,894 | +$34 |
| AKE | 2h | 7 | 29% | +34.91% | +$2,444 | -$1,595 |
| PENGU | 2h | 33 | 21% | +6.72% | +$2,286 | -$1,656 |

A second program gave identical trades on all 43 coin and timeframe pairs tried (12 coins). 10/20 results did not change.
Limits as above; 50/100 was chosen after seeing 10/20, and $1,000 is above 5% of candle volume on 78% of the 1h trades (6% on 1D).

# EMA 50/100 with an EMA 200 filter (2026-12-26, third try, variants 444 to 451)

The buy also needs the close of the cross candle above EMA 200; a cross below it is skipped, with no late entry. Exits do not change.
Run: `ema_cross_test.py 50/100 above200 [stop]`.

Evidence summary (the decision is the user's): BTC 2h improves to +$482 and meets 3 of 5 marks, the most so far, but t is 1.00 and it loses
without its best 2 trades. All coins together still lose on every timeframe. The filter helps a little, within the range of chance.

| BTC, from 1 June 2024 | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades / winning | 102 / 25% | 35 / 37% | 20 / 30% | 4 / 25% |
| Average trade | -0.80% | +1.38% | +1.09% | -4.46% |
| Total, $1,000 a trade (without the filter) | -$818 (-$763) | +$482 (+$362) | +$217 (+$177) | -$178 (same trades) |
| Before costs and funding | -$399 | +$706 | +$393 | -$21 |
| Whole account in each trade (worst fall) | -60% (-72%) | +47% (-24%) | +11% (-33%) | -22% (-42%) |
| 2024 / 2025 / 2026 | +174 / -593 / -400 | +330 / -17 / +170 | +301 / -116 / +32 | +37 / -6 / -209 |
| 1. Before / from 1 July 2025 | -$146 / -$672 no | +$455 / +$28 yes | +$309 / -$91 no | +$31 / -$209 no |
| 2. t at least 3.8 | -1.66 no | 1.00 no | 0.39 no | -0.44 no |
| 3. Beats 95% of shifted copies | 17% no | 97% yes | 84% no | 46% no |
| 4. Without the best 2 trades | -$1,274 no | -$46 no | -$409 no | -$396 no |
| 5. Beats holding the perpetual, smaller fall | no | yes | yes | yes |
| With a 5% stop | -$833 | +$422 | +$270 | +$109 |

| All coins | 1h | 2h | 4h | 1D |
| :--- | ---: | ---: | ---: | ---: |
| Trades | 12,476 | 5,804 | 2,520 | 183 |
| Winning trades | 24% | 24% | 24% | 14% |
| Average trade (t) | -0.91% (-1.45) | -1.45% (-1.38) | -1.41% (-0.79) | -14.70% (-2.31) |
| Before all costs | -0.66% | -1.18% | -1.13% | -14.33% |
| Randomly shifted signals | -0.63% | -0.91% | -1.34% | +1.04% |
| Before / from 1 July 2025 | -0.16 / -1.17% | -0.65 / -1.74% | +1.49 / -2.50% | -8.41 / -16.35% |
| 2024 / 2025 / 2026 | +1.84 / -1.58 / -1.02% | +3.20 / -3.23 / -1.21% | +3.67 / -3.68 / -1.19% | -6.34 / -17.63 / -14.88% |
| Total | -$1,13,478 | -$84,245 | -$35,523 | -$26,896 |
| Largest fall of the running total | $1,58,199 | $1,35,328 | $90,731 | $44,077 |
| Average trade with a 5% stop | -0.54% | -0.48% | -0.36% | -3.57% |
| **Skipped trades** (share) | 1,961 (14%) | 1,021 (15%) | 454 (15%) | 95 (34%) |
| Average skipped trade | -1.49% | -1.66% | -4.11% | -18.75% |
| Kept minus skipped (t) | +0.58% (1.00) | +0.20% (0.20) | +2.70% (1.77) | +4.05% (0.64) |

BTC 2h: six trades skipped (-3.6%, +1.0%, -4.8%, -5.5%, -4.8%, +5.7%), $120 saved. Dropping six at random saves as much 15% of the time.

Best 15 of the first half, then the second half: 1h +118% then -65%, 2h +157% then -32%, 4h +162% then -60%, 1D too few.
Live ten: +$10,734, +$6,163, +$3,698, -$2,795 (hindsight; without the filter +$12,142, +$8,912, +$2,970, -$3,200).

Top 10 coins, each on its best timeframe, same filters as above (hindsight):

| Coin | Timeframe | Trades | Winning | Average trade | Profit | Without best 2 trades |
| :--- | :---: | ---: | ---: | ---: | ---: | ---: |
| BEAT | 2h | 8 | 50% | +59.09% | +$4,727 | +$128 |
| VVV | 4h | 14 | 40% | +30.77% | +$4,616 | +$504 |
| ARIA | 2h | 6 | 33% | +67.92% | +$4,075 | -$707 |
| HBAR | 2h | 42 | 19% | +8.93% | +$3,841 | -$1,605 |
| EVAA | 1h | 32 | 31% | +10.91% | +$3,490 | +$630 |
| M | 2h | 25 | 16% | +13.61% | +$3,403 | -$1,470 |
| MOODENG | 4h | 14 | 21% | +22.24% | +$3,113 | -$1,209 |
| AKE | 1h | 11 | 36% | +24.71% | +$2,718 | -$59 |
| PENGU | 2h | 29 | 23% | +8.73% | +$2,618 | -$1,324 |
| ZEC | 1h | 38 | 33% | +5.74% | +$2,237 | +$705 |

A second program gave identical trades on all 43 coin and timeframe pairs tried. Limits as above; on 1D the EMA 200 of most coins is not
fully settled after 200 candles.

# Coins the user may trade, and picking coins from the winners list (2026-12-26)

Script: `ema_cross_coins.py`. Coins from each coin's own start on Delta (BTC, ETH, SOL from spring 2024, so BTC differs a little from the
tables above). Total of $1,000 trades after costs. The decision is the user's.

| Best version of each coin | Trades | Winning | Profit | Without best 1 / 2 | Before / from July 2025 | Beats random | t |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BTC 10/20 1D | 20 | 25% | +$290 | -$165 / -$379 | +$334 / -$44 | 91% | 0.50 |
| BTC 50/100 above 200, 2h | 41 | 34% | +$261 | -$22 / -$267 | +$233 / +$28 | 89% | 0.52 |
| ETH 50/100 4h | 19 | 37% | +$759 | +$124 / -$280 | +$149 / +$610 | 93% | 0.82 |
| ETH 10/20 1D | 15 | 33% | +$743 | +$114 / -$273 | +$174 / +$569 | 94% | 0.83 |
| SOL 50/100 above 200, 2h | 42 | 40% | +$351 | +$44 / -$192 | +$310 / +$41 | 88% | 0.62 |
| VVV 50/100 above 200, 4h | 15 | 40% | +$4,616 | +$1,657 / +$504 | -$24 / +$4,639 | 81% | 1.34 |
| VVV 10/20 4h | 79 | 33% | +$3,713 | +$2,407 / +$1,485 | +$599 / +$3,114 | 95% | 1.52 |
| BEAT 10/20 2h | 83 | 31% | +$5,299 | +$273 / -$587 | none / +$5,299 | 99% | 1.01 |
| BEAT 50/100 1h | 28 | 39% | +$4,903 | +$1,754 / +$173 | none / +$4,903 | 92% | 1.54 |

- BTC, ETH and SOL lose on 1h with all three rules. VVV makes money on all 10 versions with enough trades, BEAT on all 9.
- These are the best of up to 10 versions a coin, chosen afterwards.

Picking: every quarter from October 2024, the 5 coins with the most profit so far, trading only the next quarter's entries:

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 10/20 | -$2,645 (3 of 9 quarters up) | -$6,397 (3 of 9) | -$2,587 (4 of 9) |
| 50/100 | -$4,171 (4 of 9) | -$3,405 (3 of 9) | -$3,726 (3 of 9) |
| 50/100 above 200 | -$1,101 (4 of 9) | -$4,187 (2 of 9) | -$3,681 (2 of 9) |

All nine lose. Per trade, the picks beat the average of all eligible coins in 4 of 9 versions. One picking rule, fixed before the run.

# VVV 4h, 50/100 above EMA 200, no stop: leverage (2026-12-26)

The user chose this for live use (`ema_trend`). Liquidation taken at 1/leverage minus 2.5% to 5% maintenance margin, on hourly lows:

| Leverage | Liquidated trades of 15 | Total, $1,000 a trade |
| :--- | ---: | ---: |
| 1x, 2x, 3x | 0 | +$4,616 |
| 4x | 1 | +$4,572 |
| 5x | 4 to 6 | +$1,300 to +$1,181 |

Deepest dip 23.2%. Live size (1.5% risk over 2 x ATR) puts 9% to 35% of the wallet in a trade; the worst one cost 3.9% of the wallet.
The live class gives the same 14 closed trades as the backtest on Delta candles.

# VVV 4h on Heikin Ashi candles (2026-12-26, `ema_cross_ha.py`)

Same rule, asked for by the user. Averages and the EMA 200 check use the Heikin Ashi close; fills stay on real prices.

| VVV 4h, $1,000 a trade | Standard | Heikin Ashi |
| :--- | ---: | ---: |
| Trades, winners | 15, 40% | 15, 40% |
| Average trade | +30.77% | +29.19% |
| Total | +$4,616 | +$4,378 |
| Without the best 1 / best 2 | +$1,657 / +$504 | +$1,526 / +$364 |
| Before / after 1 July 2025 | -$24 / +$4,639 | +$14 / +$4,364 |
| Worst trade, deepest dip | -20.8%, 23.2% | -19.3%, 21.7% |
| Largest fall, closed trades | $581 | $503 |
| t, beats random timing | 1.34, 81% | 1.33, 78% |

The same 15 trades, 0 to 4 hours apart. One exit (8 October 2026, 24.31 against 21.80) makes the whole gap of $238.
VVV on 1h: $3,267 against $3,420 with Heikin Ashi; 2h: $2,508 against $2,635; 1d: one open trade each.
All 256 coins on 4h: -$35,523 against -$39,070; Heikin Ashi better on 113, worse on 133 (t of the gap -1.13).
The live class gives the same trades and totals on both candle types.
Live size would change too: the ATR is about 18% larger on Heikin Ashi candles, so the average position falls from 20.7% to 17.3%
of the wallet. Adding up the trades at live size: +76.4% of the wallet on standard, +57.4% on Heikin Ashi; worst trade -3.9% against -2.7%.

Margin cap lowered from 17.5% to 10% of the wallet at 2x (user decision 2026-12-26). At live size, standard candles: the 15 trades
add up to +61.5% of the wallet instead of +76.4%, +10.3% instead of +15.4% without the best 2; worst trade -3.1% instead of -3.9%.
The cap binds on 6 of the 15 trades instead of 2.

Cap lowered again to 7% (user decision 2026-12-27): +51.5% of the wallet, +7.3% without the best 2, worst trade -2.7%; the cap binds on 13 of 15.

# VVV with Donchian's partial take-profit (2026-12-27, `ema_cross_partial.py`)

Sell 50% at entry + 6 x ATR (exponential, 16), hold the rest to the EMA cross. $1,000 a trade, standard candles.

| | Hold all | 4 x ATR | 6 x ATR | 8 x ATR | 10 x ATR |
| :--- | ---: | ---: | ---: | ---: | ---: |
| 4h total | +$4,616 | +$2,526 | +$2,675 | +$2,925 | +$3,057 |
| 4h without best 2 | +$504 | +$227 | +$261 | +$383 | +$401 |
| 2h total | +$2,508 | +$1,647 | +$1,343 | +$1,528 | +$1,863 |
| 1h total | +$3,267 | +$2,187 | +$2,333 | +$2,461 | +$2,553 |

4h, 6 x ATR: target hit on 7 of 15 trades, better on 4 and worse on 3; win rate 47% against 40%; largest fall $509 against $581;
t 1.32 against 1.34; worst trade the same, -20.8%. At live size on a $1,000 wallet: +$299 against +$511. A separate recount on hourly
prices gave +$2,674. About 469 variants tried on this data.
