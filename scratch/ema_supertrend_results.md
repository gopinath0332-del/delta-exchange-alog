# EMA + Supertrend (crude oil Pine script) on all Delta coins (2026-12-29)

Rules from [crude-oil-mini-EMA-Supertrend.pine](../pine/crude-oil-mini-EMA-Supertrend.pine), tested with [ema_supertrend_test.py](ema_supertrend_test.py); rules and
pass marks were fixed in its header first. March 2024 to 25 December 2026, all 226 crypto perpetuals, delisted included.
63 tokenised stocks, funds, gold, silver and oil are left out; the first run held them by mistake, and no pass mark changed. $1,000 a trade, 1x,
not reinvested, 0.05% fee and 0.10% slippage a side (no slippage on the target), real funding, long and short, no stop.
This is evidence; whether to use it is the user's decision.

- **default:** Supertrend 10 / 3, target 2 ATR (the Pine file's defaults until 2026-12-29; since then it has the `mine` values).
- **mine:** Supertrend 10 / 13, target 5.5 ATR (the user's crude oil settings).

## All coins together

| Average trade after costs, unless stated | default 1h | 2h | 4h | 1d | mine 1h | 2h | 4h | 1d |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Trades | 22,821 | 10,375 | 4,543 | 547 | 12,904 | 4,964 | 2,142 | 315 |
| Win rate | 38% | 41% | 45% | 59% | 46% | 50% | 53% | 43% |
| Average trade | -0.33% | -0.14% | +0.85% | +3.82% | -0.71% | -0.19% | -0.15% | -6.88% |
| t (needs 3.8) | -2.06 | -0.33 | 1.05 | 1.26 | -2.00 | -0.19 | -0.09 | -1.05 |
| Total | -$74,294 | -$14,159 | $38,585 | $20,913 | -$91,005 | -$9,545 | -$3,256 | -$21,684 |
| Total, closed trades only | -$79,807 | -$25,798 | $3,777 | -$16,465 | -$1,00,892 | -$29,529 | -$44,466 | -$38,744 |
| Before costs and funding | -0.01% | +0.26% | +1.40% | +5.57% | -0.37% | +0.29% | +0.61% | -3.80% |
| Longs / shorts | -0.51 / -0.19% | -0.68 / +0.25% | -0.89 / +1.96% | -9.96 / +9.32% | -1.55 / -0.02% | -2.01 / +1.19% | -5.95 / +4.02% | -29.12 / +6.08% |
| 2024 | +0.31% | +0.37% | +0.04% | -13.82% | +0.96% | +0.76% | -2.26% | -52.24% |
| 2025 | -0.49% | -0.57% | +0.57% | +9.74% | -1.63% | -2.20% | -1.21% | +8.18% |
| 2026 | -0.35% | +0.06% | +1.31% | +1.08% | -0.48% | +0.97% | +1.20% | -5.35% |
| Same signals at random times | -0.16% | +0.09% | +0.61% | +9.84% | -0.08% | +0.35% | +1.68% | +15.64% |
| Coins that made money | 30% | 49% | 67% | 69% | 31% | 50% | 56% | 45% |
| Worst fall of the running total | $1,01,066 | $60,208 | $35,220 | $21,524 | $1,21,813 | $71,908 | $61,103 | $26,328 |

| Pass mark (halves split at 1 July 2025) | default 1h | 2h | 4h | 1d | mine, all four |
| :--- | :--- | :--- | :--- | :--- | :--- |
| 1. Average above zero in both halves | no | no | yes | no | no |
| 2. t at least 3.8 | no | no | no | no | no |
| 3. Beats random times in both halves | no | no | yes | no | no |
| 4. Above zero without the best 3 coins | no | no | yes | yes | no |
| 5. Closed trades alone make money | no | no | yes, $3,777 | no | no |

The average coin fell about 55 to 60%, so shorts at random times gained too (default 4h: +1.50%). Most of the default 4h profit is in
157 shorts still open on the last day.

## Top 10 coins

Live coins with at least 5 closed trades and $25,000 daily volume. **Picked after the test, so this is hindsight.** "Beats random":
share of 200 copies of the coin's signals moved in time that made less. "Worst fall" includes open profit given back.

**default, any timeframe**

| Coin | TF | Trades | Win rate | Average trade | Profit | Without best 2 | Before / from July 2025 | Worst fall | Beats random |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BEAT | 2h | 18 | 50% | +17.2% | $3,098 | $22 | new coin / $3,098 | $5,050 | 95% |
| PENGU | 2h | 46 | 59% | +5.0% | $2,285 | $1,024 | $1,440 / $845 | $714 | 96% |
| HBAR | 2h | 78 | 46% | +2.9% | $2,270 | -$144 | $1,963 / $308 | $1,365 | 97% |
| VVV | 4h | 20 | 50% | +10.0% | $2,006 | $239 | -$5 / $2,011 | $829 | 91% |
| ARIA | 4h | 7 | 57% | +24.2% | $1,693 | $96 | new coin / $1,693 | $1,289 | 87% |
| GRIFFAIN | 4h | 20 | 75% | +8.1% | $1,614 | $1,009 | $663 / $951 | $603 | 88% |
| ENA | 4h | 35 | 57% | +4.5% | $1,575 | $743 | $602 / $973 | $866 | 84% |
| AIOT | 1h | 31 | 55% | +5.0% | $1,545 | $234 | new coin / $1,545 | $641 | 96% |
| ZEC | 2h | 31 | 65% | +4.4% | $1,354 | $191 | new coin / $1,354 | $607 | 87% |
| SAGA | 2h | 58 | 50% | +2.2% | $1,292 | $585 | $853 / $440 | $1,266 | 64% |

**default, 1h and 2h only**

| Coin | TF | Trades | Win rate | Average trade | Profit | Without best 2 | Before / from July 2025 | Worst fall | Beats random |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| BEAT | 2h | 18 | 50% | +17.2% | $3,098 | $22 | new coin / $3,098 | $5,050 | 95% |
| PENGU | 2h | 46 | 59% | +5.0% | $2,285 | $1,024 | $1,440 / $845 | $714 | 96% |
| HBAR | 2h | 78 | 46% | +2.9% | $2,270 | -$144 | $1,963 / $308 | $1,365 | 97% |
| AIOT | 1h | 31 | 55% | +5.0% | $1,545 | $234 | new coin / $1,545 | $641 | 96% |
| ENA | 2h | 74 | 53% | +1.8% | $1,358 | $662 | $442 / $916 | $712 | 86% |
| ZEC | 2h | 31 | 65% | +4.4% | $1,354 | $191 | new coin / $1,354 | $607 | 87% |
| SAGA | 2h | 58 | 50% | +2.2% | $1,292 | $585 | $853 / $440 | $1,266 | 64% |
| BTW | 1h | 11 | 55% | +11.2% | $1,235 | $39 | new coin / $1,235 | $864 | 90% |
| DOGE | 2h | 68 | 53% | +1.6% | $1,068 | $136 | $928 / $140 | $496 | 90% |
| LAB | 2h | 11 | 64% | +9.1% | $1,003 | -$288 | new coin / $1,003 | $1,359 | 76% |

**mine, any timeframe**

| Coin | TF | Trades | Win rate | Average trade | Profit | Without best 2 | Before / from July 2025 | Worst fall | Beats random |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ENA | 2h | 25 | 76% | +14.5% | $3,635 | $1,774 | $1,537 / $2,098 | $1,157 | 96% |
| BEAT | 1h | 19 | 63% | +15.6% | $2,968 | $626 | new coin / $2,968 | $7,898 | 88% |
| SUI | 4h | 14 | 64% | +17.0% | $2,378 | $441 | $1,504 / $873 | $1,192 | 86% |
| ARIA | 1h | 17 | 35% | +13.7% | $2,324 | -$740 | new coin / $2,324 | $2,197 | 88% |
| MUBARAK | 1h | 41 | 54% | +5.6% | $2,286 | -$241 | $756 / $1,530 | $1,743 | 92% |
| EVAA | 1h | 28 | 64% | +7.5% | $2,107 | -$167 | new coin / $2,107 | $3,208 | 82% |
| VVV | 1h | 48 | 46% | +4.2% | $2,006 | -$773 | -$175 / $2,180 | $1,738 | 84% |
| MOODENG | 2h | 29 | 59% | +6.5% | $1,882 | -$312 | $2,316 / -$434 | $2,663 | 72% |
| BLUR | 2h | 39 | 67% | +4.6% | $1,781 | $1,142 | $698 / $1,083 | $512 | 90% |
| RIVER | 2h | 7 | 86% | +25.2% | $1,764 | $671 | new coin / $1,764 | $908 | 88% |

**mine, 1h and 2h only**

| Coin | TF | Trades | Win rate | Average trade | Profit | Without best 2 | Before / from July 2025 | Worst fall | Beats random |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| ENA | 2h | 25 | 76% | +14.5% | $3,635 | $1,774 | $1,537 / $2,098 | $1,157 | 96% |
| BEAT | 1h | 19 | 63% | +15.6% | $2,968 | $626 | new coin / $2,968 | $7,898 | 88% |
| ARIA | 1h | 17 | 35% | +13.7% | $2,324 | -$740 | new coin / $2,324 | $2,197 | 88% |
| MUBARAK | 1h | 41 | 54% | +5.6% | $2,286 | -$241 | $756 / $1,530 | $1,743 | 92% |
| EVAA | 1h | 28 | 64% | +7.5% | $2,107 | -$167 | new coin / $2,107 | $3,208 | 82% |
| VVV | 1h | 48 | 46% | +4.2% | $2,006 | -$773 | -$175 / $2,180 | $1,738 | 84% |
| MOODENG | 2h | 29 | 59% | +6.5% | $1,882 | -$312 | $2,316 / -$434 | $2,663 | 72% |
| BLUR | 2h | 39 | 67% | +4.6% | $1,781 | $1,142 | $698 / $1,083 | $512 | 90% |
| RIVER | 2h | 7 | 86% | +25.2% | $1,764 | $671 | new coin / $1,764 | $908 | 88% |
| PENGU | 1h | 58 | 43% | +3.0% | $1,725 | -$108 | $2,292 / -$567 | $1,750 | 86% |

## Do good coins stand out, or repeat?

- **Beating 95% of random copies:** luck alone gives about 5% of coins. Found: default 1h 1.7%, 2h 1.8%, 4h 0%; mine 1h 0%, 2h 0.6% (ENA only), 4h 0%.
- **Best 5 coins so far, traded only in the next quarter (9 quarters):**

| | 1h | 2h | 4h |
| :--- | ---: | ---: | ---: |
| default | -$1,325 | +$16 | +$1,982 (4 of 9 quarters up) |
| mine | -$6,619 | -$2,803 | +$497 (3 of 9; -$460 without the best quarter) |

- **ENA, mine:** 2h +$3,635 and 4h +$2,498, but 1h -$1,212. On 6 of 25 trades (2h) price went over 20% against the position, and one long
  (September 2024 to January 2025) made $1,196.
- **ETH, mine (singled out after the test, so also hindsight):** 1h +$780 (58 trades), 2h +$1,052 (27), 4h +$996 (15), a profit in both halves and without the best 2 on all three.
  It beats 88 to 91% of random copies, t 1.2 to 1.6. But 1d lost $2,022 (7 trades), and 5m, 15m and 30m all lost.
  With the default settings: 1h -$220, 2h +$147, 4h +$187, 1d -$84.
- **BTC:** default 1h -$161, 2h -$373, 4h -$114; mine -$490, +$92, +$126.

## 5m, 15m, 30m (from July 2024, information only)

Total profit. Only these five coins have shorter candles.

| | BTC | ETH | SOL | XRP | DOGE |
| :--- | ---: | ---: | ---: | ---: | ---: |
| default 5m | -$1,677 | -$1,314 | -$2,097 | -$1,212 | -$1,311 |
| default 15m | -$742 | -$1,320 | -$1,108 | $245 | -$156 |
| default 30m | -$703 | -$188 | -$925 | $771 | $35 |
| mine 5m | -$848 | -$1,646 | -$805 | $694 | -$49 |
| mine 15m | -$106 | -$239 | -$393 | -$468 | $1,059 |
| mine 30m | -$370 | -$100 | -$338 | $381 | -$179 |

On 5m most coins gain before costs (default BTC +$510) and lose after them.

## Heikin Ashi against normal candles (`mine` settings, asked for after the results above)

Run with `mine ha`. EMAs, Supertrend, ATR and closes use Heikin Ashi candles; fills, target hits, funding and costs stay on real prices.
The ten coins are the `mine` top 10, which was picked **on normal candles**, so this comparison favours normal candles.

| Coin | TF | Trades, normal / HA | Win rate | Profit | Without best 2 | Worst trade |
| :--- | :--- | ---: | ---: | ---: | ---: | ---: |
| ENA | 2h | 25 / 24 | 76% / 67% | $3,635 / $2,791 | $1,774 / $1,218 | -29% / -28% |
| BEAT | 1h | 19 / 15 | 63% / 67% | $2,968 / $2,479 | $626 / $243 | -50% / -62% |
| SUI | 4h | 14 / 13 | 64% / 54% | $2,378 / $886 | $441 / -$909 | -34% / -54% |
| ARIA | 1h | 17 / 9 | 35% / 44% | $2,324 / $2,977 | -$740 / -$68 | -19% / -18% |
| MUBARAK | 1h | 41 / 31 | 54% / 58% | $2,286 / $2,441 | -$241 / $66 | -31% / -31% |
| EVAA | 1h | 28 / 24 | 64% / 63% | $2,107 / $1,198 | -$167 / -$714 | -57% / -95% |
| VVV | 1h | 48 / 34 | 46% / 50% | $2,006 / $1,961 | -$773 / -$599 | -25% / -42% |
| MOODENG | 2h | 29 / 21 | 59% / 48% | $1,882 / $1,161 | -$312 / -$970 | -20% / -59% |
| BLUR | 2h | 39 / 30 | 67% / 63% | $1,781 / $1,487 | $1,142 / $794 | -31% / -29% |
| RIVER | 2h | 7 / 6 | 86% / 100% | $1,764 / $1,594 | $671 / $855 | -34% / none lost |
| **Sum** | | 267 / 207 | | **$23,130 / $18,975** | | |

Filling at Heikin Ashi prices, as TradingView does on such a chart by default, would show $24,812 instead of $18,975: 31% too much.

All 226 coins, no hindsight:

| Average trade (total) | 1h | 2h | 4h | 1d |
| :--- | ---: | ---: | ---: | ---: |
| Normal | -0.71% (-$91,005) | -0.19% (-$9,545) | -0.15% (-$3,256) | -6.88% (-$21,684) |
| Heikin Ashi | -0.63% (-$58,698) | -0.02% (-$742) | +0.56% ($9,601) | -7.67% (-$20,085) |
| Heikin Ashi, closed trades only | -$69,056 | -$29,082 | -$45,516 | -$33,906 |
| Heikin Ashi t (needs 3.8) | -1.09 | -0.02 | 0.22 | -0.95 |
| Trades, normal / HA | 12,904 / 9,376 | 4,964 / 3,746 | 2,142 / 1,713 | 315 / 262 |
| Coins where HA did better | 55% | 51% | 46% | 54% |
| t of the monthly difference | 1.62 | 0.60 | 0.49 | 0.31 |
| Over 20% against the position, normal / HA | 6% / 10% | 19% / 28% | 42% / 51% | 71% / 70% |

- Heikin Ashi meets none of the five pass marks on any timeframe. It loses less mostly because it trades less; the difference is within luck.
- Best 5 coins so far, next quarter only: 1h -$10,112 (0 of 9 quarters up), 2h +$1,530 (7 of 9), 4h +$1,622 (4 of 9).
- These are about variants 485 to 488 on this data.

## ENA 2h and SUI 4h beside the live strategies

On 2026-12-29 the user chose `mine` with normal candles for ENA 2h and SUI 4h (`ema_supertrend`). One simulated $1,000 wallet, ENA 2x,
SUI 1x, entries 25 Dec 2025 to 25 Dec 2026, costs and funding included (`ema_supertrend_portfolio.py`):

| | 12 months | Worst drop | First half | Second half |
| :--- | ---: | ---: | ---: | ---: |
| Live strategies alone | +629.9% | 20.1% | +212.7% | +175.2% |
| + ENA | +696.9% | 20.3% | +208.3% | +201.5% |
| + SUI | +649.9% | 20.1% | +216.8% | +178.4% |
| + both | +712.0% | 20.2% | +211.4% | +206.6% |
| ENA and SUI only | +18.5% | 4.0% | +0.3% | +18.2% |

- Only 16 entries (10 ENA, 6 SUI). The first half added nothing; ENA lost money in it.
- All coins were picked after seeing these results. The engine does not know liquidation, and SUI's worst trade (2025) is before the period.
- SUI long of 11 July 2025: half closed at the target on 14 July, then price fell to 83% below the entry in the crash of October.
  It closed at -7.4% of the stake without leverage; at 2x the rest would have been liquidated.
- The live code gives the same trades as this backtest: 24 closed on ENA and 13 on SUI, same times and prices.

## With and without the 50% profit take

Asked for on 2026-12-29 (`ema_supertrend_partial.py`, variants 489 to 492). Settings `mine`, normal candles; same entries and exits, only the
half exit at 5.5 ATR removed. $1,000 a trade, 1x, after costs and funding, March 2024 to 25 December 2026.

| | ENA 2h with | ENA 2h without | SUI 4h with | SUI 4h without |
| :--- | ---: | ---: | ---: | ---: |
| Trades / won | 25 / 76% | 25 / 56% | 14 / 64% | 14 / 50% |
| Average trade | $145 | $246 | $170 | $201 |
| Profit | $3,635 | $6,160 | $2,378 | $2,809 |
| Without best 2 trades | $1,774 | $2,598 | $441 | -$443 |
| Largest fall of the curve | $1,157 | $2,078 | $1,192 | $2,539 |
| 2024 / 2025 / 2026 | 1,383 / 1,207 / 1,045 | 2,594 / 1,696 / 1,870 | 1,537 / 287 / 554 | 2,611 / -77 / 274 |
| First / second half | 1,537 / 2,098 | 2,456 / 3,704 | 1,504 / 873 | 2,431 / 378 |
| Long / short | 1,658 / 1,976 | 3,626 / 2,534 | 1,543 / 835 | 2,017 / 792 |
| t (needs 3.8) | 2.16 | 1.99 | 1.71 | 1.11 |

- ENA: without was better on 10 trades, worse on 9; two trades gave $1,700 of the extra $2,526. t of the difference 1.83.
- SUI: better on 4, worse on 8; one trade gave $1,325, more than the whole extra $431. t of the difference 0.30.

| All 226 coins, no hindsight | 1h | 2h | 4h | 1d |
| :--- | ---: | ---: | ---: | ---: |
| Average trade with | -0.71% | -0.19% | -0.15% | -6.88% |
| Average trade without | -0.99% | -0.70% | -1.91% | -8.59% |
| Coins where without did better | 32% | 38% | 26% | 43% |
| t of the difference | -1.44 | -1.05 | -2.11 | -0.60 |

| One $1,000 wallet, 12 months | With | Without |
| :--- | ---: | ---: |
| ENA and SUI only | +18.5%, drop 4.0% | +29.4%, drop 4.6% |
| All live strategies | +712.0%, drop 20.2% | +752.9%, drop 19.7% |

## Oil (OILUSD) on all timeframes

Asked for on 2026-12-29 (`ema_supertrend_oil.py`, variants 493 to 499). Settings `mine`, $1,000 a trade, 1x, 0.02% fee and 0.10% slippage a
side, funding included. OILUSD on Delta exists only since 30 September 2026, so Binance's CLUSDT (US crude, from 1 April) is the longer
check. In the same months their 4h moves had a correlation of 0.88. Both end on 25 December 2026.

| | Delta trades | Delta profit | Binance trades | Won | Average | Profit | Without best 2 | First / second half | Long / short | Largest fall | t (needs 3.8) |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| 5m | 61 | -$255 | 154 | 43% | -$0.40 | -$62 | -$166 | 171 / -233 | -30 / -32 | $295 | -0.29 |
| 15m | 22 | -$104 | 68 | 59% | $3.74 | $254 | $88 | 219 / 36 | 17 / 237 | $197 | 1.02 |
| 30m | 8 | $87 | 40 | 53% | $2.15 | $86 | -$109 | 73 / 13 | -156 / 242 | $342 | 0.28 |
| 1h | 5 | $4 | 20 | 65% | $11.64 | $233 | $15 | 131 / 102 | 51 / 182 | $383 | 0.78 |
| 2h | 3 | $70 | 17 | 41% | -$18.34 | -$312 | -$509 | -257 / -55 | 19 / -331 | $351 | -1.06 |
| 4h | 1 | $85 | 4 | 75% | $66.56 | $266 | -$35 | 181 / 86 | 54 / 212 | $180 | 1.03 |
| 1d | too short | | 0 | | | | | | | | |

- Rule fixed before the run (10+ trades and profit in both halves on Binance, profit on Delta, then highest t): 30m and 1h qualify, 1h is named.
- 1h does better than 83% of time-shifted copies (mark: 95%). Its deepest move against a trade was 14.5%.
- In one $1,000 wallet at 2x (`ema_supertrend_oil_wallet.py`) OILUSD 1h made +$1 alone
  (5 trades), and the live strategies ended at +114.5% with it against +115.4% without, 30 September to 25 December 2026.

## Limits

- **No stop.** Single shorts lost up to 401% of the stake. With `mine`, price went more than 20% against 6% of 1h, 19% of 2h and
  42% of 4h trades; at 5x that is about where a position is liquidated. Leverage and liquidation are not modelled.
- $1,000 is above 5% of average candle volume on 56 to 83% of trades from 1h to 4h, so real fills would be worse. Share for
  the coins above: ENA 2h 88%, HBAR 2h 90%, PENGU 2h 70%, BLUR 2h 92%, BEAT 2h 17%; ZEC, DOGE and ETH 2h 0%. PENGU ($35,000) and
  MOODENG ($27,000) trade very little a day.
- `mine` on 1d leaves only 2 live coins with 5 closed trades: too few to judge.
- 1-minute candles exist for the same five coins and were not tested. Other coins have nothing shorter than 1h.
- Days are UTC. TradingView may use another time zone for the "no new entry today" rule.
- About 470 variants were tried on this data before, so it is not unseen. Crude oil was not tested, at the user's request.

Checks: signals match a second, candle-by-candle version written from the Pine file; fills, target, funding and the day rule match
hand-worked cases; later candles never change earlier signals. Not compared with TradingView's own trade list.
