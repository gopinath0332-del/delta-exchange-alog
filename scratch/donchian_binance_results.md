# Live Donchian rules on Binance, January 2020 to December 2024 (2026-12-26)

**Verdict: not proven on 1h or 2h.** All four marks fail on both. The rules were run unchanged; the plan and
marks in `donchian_binance_test.py` were written before any hourly price was looked at.

391 coins tested (delisted ones included), 0.15% per side plus actual funding, live sizing on a constant wallet.
t groups trades by entry month and needs 2.4.

| % of wallet per trade | Trades | All | t | To June 2022 | From July 2022 | Without best 3 coins |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: |
| 1h | 1,35,017 | -0.064% | -2.59 | -0.015% | -0.085% | -0.066% |
| 2h | 69,054 | -0.008% | -0.18 | +0.014% | -0.018% | -0.012% |

## Information (not part of the verdict)
- Costs are not the whole reason. With no costs at all: 1h t 1.19, 2h t 1.59. At 0.18% a round trip instead of
  0.30%: 1h -0.027% (t -1.09), 2h +0.024% (t 0.53).
- Coins that made money: 28% on 1h, 49% on 2h.
- 2h shorts +0.036% (t 0.50), longs -0.062% (t -0.77). Most traded 40 coins and the rest give the same result.
- $1,000 each January in the ten most traded coins of the 90 days before, shared wallet:

| | 2021 | 2022 | 2023 | 2024 |
| :--- | ---: | ---: | ---: | ---: |
| 1h | -84.5% | -40.6% | -95.2% | -52.7% |
| 2h | -65.9% | +18.4% | -67.5% | +7.4% |

## Checks and limits
- 69,34,003 hourly candles, 396 of 396 coins. Daily highs, lows and closes agree with the daily files except on
  one or two days for 5 coins. 47 coins have a few days missing or partial. 2h candles are built from 1h;
  FTT equals Binance's own exactly, SOL to within 0.22%.
- The test code gives the same HUSD result as the Delta test code; on WLD and KITE it differs slightly
  because it drops candles without trades.
- The marks count long and short, 1h and 2h, on coins that are mostly bigger than the live Delta ones, and
  stop in 2024. The test does not say what the ten live coins will do; it says the rules have no proven edge.
