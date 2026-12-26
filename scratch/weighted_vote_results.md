# Five-indicator vote ("Weighted strategy"), all Delta coins, 1h / 2h / 4h (2026-12-26)

Verdict: **no proven edge on 1h, 2h or 4h.** 1h and 2h lose; 4h breaks even. Script: `weighted_vote_test.py`
(about 10 seconds). Full tables: `reports/weighted_vote/` (not in git).

MACD, Stochastic RSI, RSI, Supertrend and an EMA cross vote; 2 votes on one candle open a trade. Rules and default
settings from github.com/AlbertoCuadra/algo_trading_weighted_strategy v1.4.9, not tuned. $1,000 per trade, 1x, not
reinvested. 0.05% fee per side, 0.10% slippage except on targets, actual funding. Delta history from 2024 to
25 December 2026, delisted coins included.

## Pass marks (fixed before the first run)

| Average trade after costs, unless stated | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| 1. Before / from 1 July 2025 | -0.44% / -0.42% | -0.48% / -0.23% | -0.34% / +0.10% |
| 2. All trades (t, needs 3.66) | -0.42% (-9.67) | -0.29% (-3.10) | -0.00% (-0.03) |
| 3. Minus shifted signals, before / from | -0.13% / -0.12% | -0.15% / +0.11% | +0.02% / +0.49% |
| 4. Without the best 3 coins | -0.44% | -0.32% | -0.04% |
| 5. Closed trades only, total | -$4,64,905 | -$1,40,600 | -$10,879 |
| Marks met | none | none | only 3 |

Shifted signals: the same votes moved by a random time, 20 times per coin, same exits and costs.

## More numbers

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Trades (coins) | 1,08,955 (289) | 46,324 (288) | 19,662 (276) |
| Longs / shorts, average trade | -0.54% / -0.31% | -0.49% / -0.08% | -0.31% / +0.38% |
| Average trade before fees, slippage and funding (t) | -0.13% (-3.0) | -0.01% (-0.1) | +0.27% (1.75) |
| Winning trades | 41% | 41% | 39% |
| Average win / loss | +4.22% / -3.68% | +6.46% / -5.04% | +9.80% / -6.35% |
| Coins that made money | 13% | 31% | 51% |
| Average coin: strategy / holding a short | -160% / +52% | -47% / +50% | -0% / +48% |
| BTC alone | -298% | -19% | -44% |
| Total of all coins | -$4,62,894 | -$1,35,952 | -$982 |
| Largest fall of the running total | $4,62,948 | $1,38,467 | $38,662 |
| Trades that lost more than the 6% stop | 13% | 22% | 31% |
| Worst trade | -96% | -110% | -90% |
| $1,000 is above 5% of average candle volume | 86% | 78% | 63% |

Per-coin results are sums of $1,000 trades, so they can go below -100%.

- 4h shorts are the only side above zero (t 0.78). Delta coins fell by about half on average, and simply holding a short
  earned far more. Without its best five months, the 4h average is -0.31%.
- On 4h the entries beat shifted ones (t 2.37, 2.81 in the second half). That is below 3.66, so not proven, and only
  enough to pay the costs.
- The stop is checked only at the candle close, so losses run well past 6%.

## Best coins do not repeat on 1h and 2h; 4h is unclear

The best 15 coins picked with only what was known on 1 July 2025 (at least 5 closed trades, later delisted coins included):

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| Best 15, before | +74.2% | +95.5% | +90.1% |
| Best 15, after: average / median | -183.8% / -179.2% | -24.8% / -12.4% | +49.3% / +66.8% |
| Best 15, after, without the best 2 | -221.8% | -50.3% | +36.0% |
| All eligible coins, after | -161.0% | -31.7% | +17.9% |
| Coins of the 15 that made money after | 2 | 6 | 10 |
| Random 15 coins that did at least as well | 76% | 38% | 4% |
| Rank correlation, before and after | -0.08 | 0.06 | 0.06 |

The 4h result is not proof: it is one split and the best of three timeframes, the coins move together, and the ranking
of all coins says nothing (0.06). It was looked at after the main results and was never a pass mark. The script's own
"best 15" printout uses today's coin list and volume, so use this table instead.

Top 15 of the whole period, picked with hindsight, not a coin list to trade: AIN 2h, SAGA 4h, EVAA 1h, AVAAI 4h,
RUNE 4h, LINK 4h, BERA 4h, FARTCOIN 2h, SPX 1h, GRIFFAIN 4h, TST 4h, GALA 4h, SIREN 2h, PENGU 2h, PIPPIN 2h.

## Checks

- Self-check on made-up candles: targets, moved stop, gap fills, funding, flips, the 7-candle wait, and future candles
  never change past trades.
- A separate line-by-line port of the Pine script gave identical trades on 82 of 83 coin and timeframe combinations.
  The exception, BTC 1h, came from rounding on flat candles in early 2024, when BTC hardly traded on Delta; without
  its first 1,000 candles all 500 trades are identical.
- Ignoring flat candles everywhere gives t -9.14, -2.96 and 0.02: the same verdict.

## Limits

- Earlier tests used this data, so it is not unseen. These are roughly variants 280 to 282 on it.
- The author's +1,700% on Binance BTC 4h in 2021 was not checked: tests here use Delta data only.
- Real results would be worse: $1,000 is large for most of these candles, and targets are assumed to fill on any touch.
- No leverage, margin limit, liquidation or shared wallet.
