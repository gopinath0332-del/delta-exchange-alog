# RSRS and VCP on all Delta coins: rejected (2026-12-26)

Rules from `whchien/ai-trader`, default settings, long only, tested with [rsrs_vcp_test.py](rsrs_vcp_test.py). Up to 289 coins with
enough history, delisted included, January 2024 to 25 December 2026. $1,000 per trade, no leverage, fees 0.05% and slippage
0.10% per side, real funding. Judged as published (no stop); the 5% stop is extra information.

## Average trade after costs

| | 1h | 2h | 4h | 1d |
| :--- | ---: | ---: | ---: | ---: |
| **RSRS, published** | -0.80% (t -1.54) | -1.19% (t -1.40) | -1.62% (t -1.07) | -12.16% (t -4.13) |
| RSRS, 5% stop | -0.53% (t -2.10) | -1.04% (t -3.09) | -1.17% (t -2.30) | -1.91% (t -3.19) |
| **VCP, published** | -0.44% (t -1.00) | -1.31% (t -1.66) | +0.74% (t 0.30) | too few trades (23) |
| VCP, 5% stop | -0.10% (t -0.23) | -0.98% (t -1.67) | -0.28% (t -0.16) | too few trades (23) |
| RSRS trades | 25,084 | 14,213 | 7,353 | 861 |
| VCP trades | 1,005 | 390 | 254 | 23 |

The bar is t 3.66. No version passes on any timeframe.

- RSRS also loses before costs on every timeframe. On all four it does no better than the same signals moved to random times.
- VCP 4h is the only positive result as published: +$1,890 on 254 trades. The first half lost (-1.59% a trade), and without the
  best three coins (M, AIN, ARIA) it is -2.08% a trade. Luck, not an edge.

## Ten live coins, published rules (total at $1,000 a trade)

| | 1h | 2h | 4h | 1d |
| :--- | ---: | ---: | ---: | ---: |
| RSRS | +$9,444 (973) | +$2,486 (487) | -$508 (267) | -$6,025 (34) |
| VCP | +$3,605 (61) | -$80 (30) | -$167 (20) | -$724 (1) |

Not evidence: these coins were picked because they had already trended. RSRS 1h is EVAA alone (+$9,792; the other nine lose
$348). VCP 1h is H and BEAT (+$3,767; the other eight lose $162).

## Do the best coins repeat?

RSRS, best 15 of the first half, then the second half: 1h +129% then -93%, 2h +151% then -75%, 4h +202% then -85%, 1d +76% then
-70%. The lists hold coins that are still live today, which flatters them, and they still fail.

## Checks

- Self-checks: both rules match slow window-by-window versions; future candles never change past signals.
- A second program sharing no code: all 1,672 VCP trades identical in both versions. RSRS differs on 17 coin and timeframe
  combinations. All 67 candles behind that are exact ties (slope exactly 0.5 or 0.8, checked with fractions), where rounding
  decides. The average trade agrees to 0.001 percentage points.

## Limits

- Earlier tests used this data. These are about variants 304 to 319 on it.
- $1,000 is above 5% of average candle volume on 75% of RSRS 1h trades, so real fills would be worse. VCP does not have this
  problem because it needs $2,000,000 traded in 24 hours.
- The VCP volume rule ($2,000,000 on a daily candle in the repo) is read as $2,000,000 in the last 24 hours on every timeframe.
- After a stop the test waits for the sell condition before buying again. No leverage, liquidation or shared wallet.
