# Adaptive RSI: Researched Strategy (Not Live)

**Status on 2026-12-27: saved for possible future use. Not live, not approved, no code in this repo.** The user decides whether to use it. The live strategies are in [live_strategy_guide.md](live_strategy_guide.md).

A mean-reversion rule: buy falls that start to recover, short rises that start to weaken. The RSI levels move with the trend instead of staying at 70/30. The idea comes from a [David Stendahl interview](https://www.youtube.com/watch?v=SW4Hye-_1_4); he gives no exact rules, so the rules below are our own version, fixed before any profit was seen.

## 1. Rules

Closed 4-hour candles, normal prices (not Heikin Ashi). They close at 1:30, 5:30 and 9:30, AM and PM, IST. RSI and ATR use 14 candles with Wilder smoothing.

| Trend | Low level | High level | Exit level |
| :--- | :---: | :---: | :---: |
| Up: close above the 200 EMA | 40 | 80 | 60 |
| Down: close below the 200 EMA | 20 | 60 | 40 |

- **Long:** RSI was below the low level and now closes at or above it. Buy at the next candle's open.
- **Short:** RSI was above the high level and now closes at or below it. Sell short at the next candle's open.
- **RSI exit:** RSI closes at or past the exit level (at or above for a long, at or below for a short). Close at the next open. The level follows the current trend, even if it changed during the trade.
- **Stop:** in the market, 3 x ATR of the signal candle from the entry price. It does not move.
- **Trend flip:** the levels jump when the trend changes. RSI must have been past both the previous and the current level, or the jump itself looks like a signal.
- **No trade when** the coin already has a position, averages under $1 million a day over 20 days, or has under 250 candles (about 42 days) of history.
- **Size as tested:** at most 10 trades, each 10% of the wallet, no leverage, busiest coins first.

## 2. Backtest

All Delta coins that met the volume rule, delisted ones included, no tokenised stocks or metals. July 2024 to 18 December 2026. Costs: 0.05% fee + 18% GST + 0.10% slippage a side, plus hourly funding.

| After costs | Fixed 70/30 | Adaptive |
| :--- | ---: | ---: |
| Trades | 2,518 | 1,778 |
| Win rate | 63% | 60% |
| Average trade | -0.15% | +0.55% |
| Average win / loss | +6.5% / -11.3% | +7.8% / -10.1% |
| Longs / shorts, average | -0.03% / -0.26% | +0.18% / +0.85% |
| 2024 / 2025 / 2026, average | -0.82% / +0.31% / -0.45% | -1.02% / +0.47% / +0.92% |
| Profit, $1,000 a trade | -$3,855 | $9,851 |
| Wallet with 10 places | -39.2% | +90.5% |
| Worst fall of that wallet | -55.4% | -44.3% |
| t score | -0.58 | 1.20 |

Pass marks for adaptive, fixed before the run: **3 of 6 met.**

| Mark | Met? | Figure |
| :--- | :--- | :--- |
| Average trade above zero before 2026 and in 2026 | Yes | +0.22%, +0.92% |
| t score at least 3.66 | No | 1.20, so it could be luck |
| Better than fixed in both periods, t of the difference at least 1.96 | No | better in both, t 1.51 |
| Beats 95% of the same trends shifted in time | No | 84%; mistimed trends still averaged +0.31% |
| Above zero without the best three coins | Yes | +0.37% |
| Better than fixed in 8 of 9 changed settings | Yes | 8 of 9 |

**Weak points**
- Shorts made 86% of the profit, in a mostly falling market.
- Without the best 1% of trades the average falls to +0.14%. RSI 7 lost 0.34% a trade.
- The 2026 data is not unseen: earlier tests used it. 22 variants were tried.
- Stop fills are optimistic in a crash.

## 3. Choosing coins

- **Past winners did not keep winning.** The 10 best coins before 2026 (at least 5 trades) averaged -2.04% in 2026; the worst half averaged +1.61%. The groups are small.
- **Volume** showed no clear pattern above $1 million a day.
- **One coin alone** is weaker evidence: 13 of 38 coins with at least 10 trades lost money.

Single coins, $1,000 a trade, after costs. Picked after the test, so this is hindsight.

| Coin | Trades | Win rate | Average trade | Profit | Without best 2 | Worst fall | t |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ADA | 39 | 77% | +2.94% | $1,147 | $822 | -$259 | 2.36 |
| ADA, no volume filter | 74 | 61% | +1.10% | $816 | | | |
| DOGE | 88 | 69% | +0.98% | $864 | $584 | -$475 | 1.36 |
| UNI | 53 | 70% | +1.57% | $833 | $590 | -$381 | 1.55 |
| LINK | 58 | 62% | +1.12% | $648 | $320 | -$291 | 1.26 |
| ETH | 97 | 63% | +0.61% | $591 | $362 | -$310 | 1.12 |
| SOL | 73 | 64% | +0.76% | $557 | $311 | -$401 | 1.07 |
| BNB | 66 | 65% | +0.56% | $371 | $176 | -$184 | 1.03 |
| BTC | 84 | 48% | -0.35% | -$296 | -$470 | -$586 | -0.83 |

Gold, silver and stock tokens (information only, all trades in 2026): 113 trades, +0.33% on average, t 0.29. Too little data to judge.

## 4. How this differs from this repo's backtests

The test ran in the Research project, not in `SharedWalletPortfolioEngine`. Fee, base slippage and funding match the settings here, but it adds GST on fees and leaves out the size-dependent slippage and the 5% volume cap. It uses 10% of the wallet a trade without leverage, not the fractional 5x sizing. **Do not compare these figures directly with the Donchian results.**

## 5. Before using it live

None of these are done:
1. Backtest it here with `SharedWalletPortfolioEngine`, together with the live strategies.
2. Choose coins by a fixed rule, not from the winners above.
3. Keep each coin in one strategy only: Delta holds one net position per coin.
   On 2026-12-27 `config/settings.yaml` lists these as live: SKYAI, RIVER, BEAT, SOXLB, H, EVAA, PI, WLD, KITE, AIOT and VVV.
   ETH and ADA are in neither live strategy.
4. Test leverage separately. The wallet above fell 44.3% with none.
5. Paper trade with the rules unchanged, and compare real fills with the 0.10% slippage, above all on stops.
6. Get the user's explicit OK, then follow "Adding a strategy" in [AGENTS.md](../AGENTS.md).

Older RSI strategies here trade the other way. For example, `rsi_200_ema` on ETH buys when RSI crosses above 70, while this rule shorts strength.

## 6. Sources

In the `Research` project next to this repo:
- `notes/2021-stendahl-simple-systems.md`: full review and results
- `adaptive_rsi_check.py`, `results/adaptive_rsi.txt`: main backtest (exact rules in `simulate()`)
- `adaptive_rsi_extra.py`, `results/adaptive_rsi_extra.txt`: coin, volume and metals checks
- `results/adaptive_rsi_trades_ETH.csv`, `results/adaptive_rsi_trades_ADA.csv`: every ETH and ADA trade
