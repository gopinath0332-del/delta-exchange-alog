# Long and short RSI 14 + EMA 200, all coins, 1h / 2h / 4h (2026-12-26)

Verdict: **no proven edge.** Script: `long_short_rsi_ema200_test.py`. Full tables: `reports/long_short_rsi_ema200/` (not in git).

Short: enter on a close below EMA 200 with RSI below 30, close on a close above EMA 200 with RSI above 60.
Long: enter on a close above EMA 200 with RSI above 70, close on a close below EMA 200 with RSI below 40.
Both exit conditions must hold on the same candle. A closing candle that also meets the opposite entry flips the position.
No stop. $1,000 per trade, no leverage, no reinvesting; 0.05% fee and 0.10% slippage per side, actual funding.
Open trades are valued at the last price. Delta data, delisted coins included, up to 25 December 2026.

| Delta, April 2024 to 25 December 2026 | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Coins / trades | 289 / 28,896 | 288 / 13,472 | 276 / 6,061 |
| Average coin | -46.2% | -24.6% | +13.3% |
| Median coin | -37.1% | -17.4% | +5.8% |
| Average coin, closed trades only | -49.7% | -32.4% | -9.3% |
| Average coin, trades still open at the end | +3.5% | +7.7% | +22.6% |
| Average coin, longs only | -37.2% | -26.9% | -7.7% |
| Average coin, shorts only | -9.0% | +2.2% | +21.0% |
| One short held all along, average coin | +51.6% | +50.2% | +48.5% |
| Average trade after costs (t) | -0.46% (-1.8) | -0.53% (-0.9) | +0.61% (0.6) |
| Rule minus random start, before costs (t) | -0.31% (-1.2) | -0.60% (-1.1) | +0.01% (0.0) |
| Winning trades | 28% | 30% | 32% |
| Trades with a 20% or larger move against them | 1% | 4% | 10% |

- Longs lose on all three timeframes. The 4h profit is all from shorts in a falling market, and from trades still open at the end: closed trades lose 9.3%.
- Largest rise against a short: 314% (1h).

## Do winners repeat? Not enough to make money

Best 15 of the first half of each coin's history, then the same coins in the second half (same filters as below):

| | First half | Second half | Second half, median | All qualifying rows, second half |
| :--- | ---: | ---: | ---: | ---: |
| Best timeframe per coin | +307.7% | -19.4% | -37.4% | -14.4% |
| 1h | +216.6% | -17.7% | -36.8% | -40.1% |
| 2h | +264.4% | -20.9% | -31.2% | -14.7% |
| 4h | +221.5% | +2.1% | -11.3% | +18.5% |

Rank correlation of the halves: 0.22 (1h), 0.09 (2h), 0.00 (4h).

## Top 15 (hindsight; best timeframe per coin)

Coins still trading, at least 5 closed trades, $25,000 average daily volume over the last 90 days (227 qualify).
Returns are in % of the $1,000 position, over the days tested, not per year.

| Coin | Best timeframe | 1h | 2h | 4h | Longs | Shorts | Closed trades (wins) | Without its 2 best trades | Largest fall | Days tested | Largest trade at 5% of volume |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| VVV | 4h | +144% | +121% | +621% | +713% | -92% | 28 (7) | -75% | 288% | 661 | $1,000 fits |
| BEAT | 2h | +515% | +549% | +181% | +486% | +63% | 24 (9) | -31% | 928% | 338 | $1,000 fits |
| PENGU | 2h | +221% | +540% | +430% | +358% | +182% | 54 (19) | +153% | 127% | 698 | $145 |
| HBAR | 2h | +137% | +469% | +383% | +391% | +79% | 88 (31) | -34% | 283% | 953 | $1,000 fits |
| H | 4h | +58% | +263% | +468% | +372% | +96% | 19 (8) | +1% | 638% | 494 | $1,000 fits |
| ARIA | 4h | -38% | +81% | +404% | +375% | +29% | 10 (2) | -74% | 348% | 222 | $1,000 fits |
| M | 1h | +325% | +285% | +181% | +394% | -68% | 107 (24) | -210% | 358% | 519 | $1,000 fits |
| AKE | 1h | +320% | +306% | +231% | +193% | +127% | 23 (8) | +104% | 392% | 148 | $1,000 fits |
| EVAA | 4h | +268% | +221% | +318% | +231% | +87% | 15 (7) | -11% | 665% | 411 | $1,000 fits |
| MOODENG | 4h | +80% | +263% | +272% | +200% | +72% | 28 (8) | -106% | 423% | 717 | $229 |
| DOGE | 4h | +100% | +207% | +266% | +145% | +122% | 40 (15) | +11% | 120% | 958 | $1,000 fits |
| GRIFFAIN | 4h | -77% | +32% | +265% | +96% | +168% | 23 (12) | +123% | 145% | 669 | $1,000 fits |
| MUBARAK | 4h | +58% | +45% | +251% | +306% | -55% | 27 (9) | -170% | 325% | 611 | $1,000 fits |
| ENA | 4h | +3% | +163% | +242% | +173% | +69% | 42 (15) | +6% | 174% | 930 | $1,000 fits |
| KAITO | 2h | +132% | +235% | +204% | +171% | +65% | 59 (20) | +3% | 148% | 656 | $127 |

- 8 of the 15 lose money without their two best trades; H, KAITO, ENA and DOGE make 11% or less.
- Largest fall is from the highest running total to the lowest after it, open profit included, so much of it is profit given back.
- 12 of the 15 had a trade with a 20% or larger move against it (53 of 597 trades), roughly a liquidation at 5x.
- The project's 5%-of-volume size limit was not applied; the last column uses the last 90 days' volume.
- With shorts only and the exit at RSI 70, the script reproduces `short_rsi_ema200_results.md` trade by trade.
- BEAT, H and EVAA are already live Donchian coins; two live strategies must not share a coin.
