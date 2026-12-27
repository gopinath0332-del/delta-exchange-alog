# Adaptive RSI: Researched Strategy (Not Live)

**Status on 2026-12-27: to implement in future (user decision). Backtest only for now: not live, not yet approved for live.** The code is in [adaptive_rsi_strategy.py](../strategies/adaptive_rsi_strategy.py); it is not in the runner, the terminal menu or `settings.yaml`, and its `check_signals` raises an error. The user decides whether to use it. The live strategies are in [live_strategy_guide.md](live_strategy_guide.md).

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

## 4. In one wallet with the live strategies

Run on 2026-12-27 with [adaptive_rsi_portfolio.py](../scratch/adaptive_rsi_portfolio.py); plan and pass marks were fixed in its header first. Live strategies as configured (Donchian on ten coins at 5x, EMA trend on VVV at 2x), a shared $1,000 wallet, 25 December 2025 to 25 December 2026, this repo's sizing, costs and funding. Adaptive RSI runs at 2x, only on coins no live strategy uses.

| | Final wallet | Return | Worst drop | Adaptive trades | Adaptive profit | Marks met |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| Live strategies alone | $7,299 | +630% | 20.1% | | | |
| + ETH | $7,489 | +649% | 20.1% | 38 | $43 | 0 of 5 |
| + ADA | $7,738 | +674% | 20.2% | 7 | $87 | 3 of 5 |
| + ETH and ADA | $7,654 | +665% | 20.1% | 45 | $132 | 2 of 5 |
| + every liquid coin (106 traded) | $9,374 | +837% | 21.8% | 727 | $1,324 | 1 of 5 |

| Pass mark | ETH | ADA | ETH and ADA | Every liquid coin |
| :--- | :--- | :--- | :--- | :--- |
| 1. Wallet higher, worst drop not larger | No, by a hair | No, by a hair | Yes | No |
| 2. Better return / worst drop in both halves | No | Yes | No | No |
| 3. Adaptive trades make money in both halves | No, $23 / -$1 | Yes, $20 / $20 | Yes, $44 / $20 | Yes, $273 / $252 |
| 4. Beats 95% of the same trades moved in time | No, 77% | Yes, 100% | No, 89% | No, 87% |
| 5. t of the daily difference at least 3.8 | No, 0.60 | No, 2.28 | No, 0.98 | No, 0.69 |

Halves split at 1 July 2026, each run from $1,000.

- **The baseline is far too good.** The live coins were picked with hindsight. Read the differences, not the returns. Part of the higher wallet is the live strategies compounding from a slightly larger balance.
- **ADA is 7 trades,** and it was named after seeing that it did best.
- **It moves separately from the live strategies:** daily correlation -0.03 to -0.07.
- **Every liquid coin:** shorts made $1,682 and longs lost $358. 52 entries were skipped because margin was full. 53 of 106 coins made money.
- **5x (information):** ETH $118, ADA $207, every liquid coin $476 with a 29.7% drop. With every liquid coin, the stop was further away than liquidation on 33% of trades (3% on ETH, none on ADA). At 2x: 3%, none and none.
- **Fixed 30/70 (information):** worse in every set. Every liquid coin fell to +378% with a 30.5% drop.
- **Alone, no live strategies, from July 2024:** ETH +6.6% (drop 4.1%), ADA +15.9% (2.4%), both +24.1% (4.7%), every liquid coin +53.8% (43.4%).

Top 10 in the "every liquid coin" run, 4-hour, dollars in that shared wallet. Picked after the test, so this is hindsight.

| Coin | Trades | Win rate | Average trade | Profit | Without best 2 |
| :--- | ---: | ---: | ---: | ---: | ---: |
| DOGE | 33 | 73% | $11.76 | $388 | $230 |
| AKE | 9 | 67% | $42.70 | $384 | -$18 |
| UNI | 20 | 80% | $17.36 | $347 | $194 |
| ZEC | 36 | 58% | $7.38 | $266 | -$20 |
| BLESS | 11 | 64% | $21.23 | $234 | -$117 |
| ZRO | 2 | 100% | $92.64 | $185 | $0 |
| BCH | 21 | 76% | $7.81 | $164 | $27 |
| PIPPIN | 16 | 62% | $10.13 | $162 | $11 |
| VELVET | 7 | 71% | $22.12 | $155 | $46 |
| MUBARAK | 4 | 75% | $33.25 | $133 | -$91 |

**Limits:** one year, not unseen data, worst drop on closed trades only, no liquidation modelled. About 470 variants were tried on this data before.

**Checks:** the script reproduces the recorded Donchian baseline (+496%, 20.1% drop). The strategy class matches the Research backtest on 1,765 of 1,768 adaptive trades; the rest sit at the $1 million volume line or were open when that test began.

**Earlier related test:** [rsi_reversal_results.md](../scratch/rsi_reversal_results.md) tested fixed RSI 30/70 with an exit at the opposite level (not the middle) on all coins and found losses on most versions. Different exits and stops, same family of idea.

## 5. Before using it live

Only the first is done:
1. ~~Backtest it here with the live strategies in one wallet.~~ Done on 2026-12-27, see section 4.
2. Choose coins by a fixed rule, not from the winners above.
3. Keep each coin in one strategy only: Delta holds one net position per coin.
   On 2026-12-27 `config/settings.yaml` lists these as live: SKYAI, RIVER, BEAT, SOXLB, H, EVAA, PI, WLD, KITE, AIOT and VVV.
   ETH and ADA are in neither live strategy.
4. Decide the leverage. Section 4 used 2x; at 5x the stop can be further away than liquidation.
5. Paper trade with the rules unchanged, and compare real fills with the 0.10% slippage, above all on stops.
6. Get the user's explicit OK, then write `check_signals` and follow "Adding a strategy" in [AGENTS.md](../AGENTS.md). `test_backtest_only` must be changed on purpose at that point.

Older RSI strategies here trade the other way. For example, `rsi_200_ema` on ETH buys when RSI crosses above 70, while this rule shorts strength.

## 6. Sources

In the `Research` project next to this repo:
- `notes/2021-stendahl-simple-systems.md`: full review and results
- `adaptive_rsi_check.py`, `results/adaptive_rsi.txt`: main backtest (exact rules in `simulate()`)
- `adaptive_rsi_extra.py`, `results/adaptive_rsi_extra.txt`: coin, volume and metals checks
- `results/adaptive_rsi_trades_ETH.csv`, `results/adaptive_rsi_trades_ADA.csv`: every ETH and ADA trade
