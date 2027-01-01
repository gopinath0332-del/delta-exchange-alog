# Donchian bands: live, mirrored short side, 20/20 (1 January 2027)

Versions, data and marks were fixed before the run; see `donchian_bands_test.py`. Example wallet $1,000.
Only the bands differ. Filter, trailing stop, margin stop, partial exit and sizing are the live ones.

| Version | Long entry / exit | Short entry / exit |
|---|---|---|
| A live | high 20 / low 9 | low 9 / high 20 |
| B mirror | high 20 / low 9 | low 20 / high 9 |
| C 20/20 | high 20 / low 20 | low 20 / high 20 |

## Live ten coins, 25 December 2025 to 25 December 2026 (coins picked with hindsight, under A's rules)

| | A live | B mirror | C 20/20 |
|---|---|---|---|
| Profit after costs | +$4,962 (+496%) | +$3,780 (+378%) | +$4,443 (+444%) |
| Worst fall (closed trades) | 20.1% | 20.5% | 16.6% |
| Trades, win rate | 1,261, 34.6% | 1,137, 34.8% | 1,094, 35.0% |
| Average trade, % of wallet | +0.161% | +0.156% | +0.175% |
| Without the best 2 trades | +$4,204 | +$3,088 | +$3,721 |
| Longs | 514, +$1,488 | 519, +$1,273 | 505, +$1,501 |
| Shorts | 747, +$3,475 | 618, +$2,507 | 589, +$2,942 |
| First half (to 30 June), own $1,000 | +172%, fall 20.1% | +155%, fall 15.5% | +171%, fall 16.3% |
| Second half, own $1,000 | +159%, fall 16.9% | +103%, fall 26.6% | +123%, fall 21.7% |
| t by entry month (bar 3.8) | 3.50 | 2.71 | 3.07 |
| t of the monthly difference to A | | -1.11 | -0.64 |
| Shorts closed by the channel | 7 | 94 | 5 |

## Random ten-coin portfolios, 100 a year, picked on volume only (unseen data)

| | A live | B mirror | C 20/20 |
|---|---|---|---|
| 2025 average return, worst fall | -74.0%, 82% | -56.8%, 74% | -60.1%, 75% |
| 2026 average return, worst fall | -66.5%, 79% | -62.4%, 74% | -61.4%, 73% |
| Average trade 2025 / 2026, % of wallet | -0.065 / -0.070 | -0.043 / -0.072 | -0.050 / -0.073 |
| Trades per portfolio 2025 / 2026 | 1,609 / 1,443 | 1,446 / 1,280 | 1,395 / 1,238 |
| Portfolios in profit 2025 / 2026 | 0% / 0% | 4% / 1% | 4% / 2% |
| Ends higher than A 2025 / 2026 | | 97% / 74% | 90% / 71% |

The portfolios share coins and market moves, so these percentages are not independent evidence.

## All 286 coins, each alone, entries from 1 January 2025

| | A live | B mirror | C 20/20 |
|---|---|---|---|
| 1h average trade, % of wallet (t) | -0.0448 (-5.30) | -0.0451 (-4.88) | -0.0444 (-4.66) |
| 2h average trade, % of wallet (t) | -0.0297 (-1.27) | -0.0347 (-1.53) | -0.0398 (-1.65) |
| 1h t of the monthly difference to A | | +1.40 | +2.17 |
| 2h t of the monthly difference to A | | -0.12 | -0.49 |

### Long/short and yearly split, average trade in % of wallet

| | A live | B mirror | C 20/20 |
|---|---|---|---|
| 1h longs / shorts | -0.068 / -0.030 | -0.066 / -0.028 | -0.067 / -0.026 |
| 2h longs / shorts | -0.071 / -0.005 | -0.072 / -0.008 | -0.081 / -0.009 |
| 1h 2025 / 2026 | -0.043 / -0.046 | -0.043 / -0.047 | -0.042 / -0.046 |
| 2h 2025 / 2026 | -0.000 / -0.049 | +0.009 / -0.063 | +0.004 / -0.069 |

On 2h, C's longs did worse than A's (t of the monthly difference -2.47, under the bar).

## Marks (each version against A)

| Mark | B mirror | C 20/20 |
|---|---|---|
| 1. Live ten: higher return, fall no deeper | missed | missed (lower return, smaller fall) |
| 2. Live ten: higher return in both halves | missed | missed |
| 3. Random: higher average return in 2025 and 2026 | met | met |
| 4. All coins: average trade above zero, 1h and 2h | missed | missed |
| 5. All coins: t of the difference at least 3.8, 1h and 2h | missed | missed |

## Reading the numbers

- Mark 3: in 2026 B and C lost less only because they traded less; their average trade was slightly worse than A's.
  In 2025 the average trade was better too, on the short side. The same holds for the 1h monthly t scores: the average trade is almost equal.
- C's smaller worst fall does not hold in both halves (16.3% against 20.1%, then 21.7% against 16.9%).
- C's gap to A on the live ten is about one coin: RIVER made $608 less, the whole gap is $519.
- B and C share the short entry, so their shorts compare the exits alone: high 9 averaged +0.158%, high 20 +0.174% on the
  live ten, and almost the same on all coins. In A only 7 short exits came from the channel.

## Limits

One year for the live ten. Delta's history is mostly a falling market, which flatters shorts.
Worst falls are on closed trades. About 501 variants tried so far. The decision is the user's.

## Per coin

Live ten:

```
A live
             trades  won  avg  profit without_best_2
symbol   tf
RIVERUSD 1h     179  39%  +$7 +$1,181          +$749
SOXLBUSD 1h     100  46%  +$8   +$820          +$389
SKYAIUSD 1h     151  32%  +$5   +$713           +$86
AIOTUSD  2h      64  28% +$10   +$657           -$63
BEATUSD  1h     216  32%  +$3   +$592          +$144
HUSD     2h     104  27%  +$4   +$413           -$10
WLDUSD   2h     109  39%  +$3   +$297           +$89
PIUSD    2h      94  41%  +$3   +$249          +$114
KITEUSD  2h     120  35%  +$1   +$158          -$186
EVAAUSD  2h     124  26%  -$1   -$118          -$536

B mirror
             trades  won  avg profit without_best_2
symbol   tf
AIOTUSD  2h      56  29% +$14  +$763           +$85
RIVERUSD 1h     167  35%  +$4  +$659          +$307
SOXLBUSD 1h      90  49%  +$6  +$574          +$234
SKYAIUSD 1h     142  33%  +$4  +$558           +$37
BEATUSD  1h     187  33%  +$3  +$528          +$106
HUSD     2h      88  33%  +$5  +$448          +$100
PIUSD    2h      84  40%  +$2  +$198           +$73
KITEUSD  2h     111  35%  +$2  +$178          -$121
WLDUSD   2h      97  40%  +$2  +$166           -$28
EVAAUSD  2h     115  23%  -$3  -$292          -$690

C 20/20
             trades  won  avg profit without_best_2
symbol   tf
SKYAIUSD 1h     132  36%  +$6  +$835          +$250
AIOTUSD  2h      55  29% +$15  +$830          +$119
SOXLBUSD 1h      86  47%  +$8  +$658          +$272
HUSD     2h      82  33%  +$8  +$640          +$259
RIVERUSD 1h     162  34%  +$4  +$573          +$174
BEATUSD  1h     185  33%  +$3  +$510           +$68
PIUSD    2h      80  44%  +$3  +$223           +$93
WLDUSD   2h      93  43%  +$2  +$199            +$0
KITEUSD  2h     107  35%  +$2  +$184          -$139
EVAAUSD  2h     112  22%  -$2  -$209          -$621
```

Top 10 of all coins. A list picked after the test is hindsight.

```
TOP 10 A live (hindsight)
             trades  won avg profit without_best_2
symbol   tf
PIUSD    1h     357  40% +$3  +$991          +$734
         2h     157  45% +$5  +$823          +$629
RIVERUSD 1h     179  39% +$4  +$744          +$539
AINUSD   2h     163  30% +$4  +$653           -$74
WLDUSD   2h     216  40% +$3  +$571          +$385
TRUMPUSD 2h     184  38% +$3  +$514          +$284
ZECUSD   2h     119  37% +$4  +$497          +$242
BIDUSD   2h      63  35% +$7  +$446          +$279
SKYAIUSD 2h      73  32% +$6  +$413          +$196
PENGUUSD 2h     223  34% +$2  +$412          +$169

TOP 10 B mirror (hindsight)
              trades  won avg profit without_best_2
symbol    tf
PIUSD     1h     322  40% +$3  +$976          +$719
          2h     146  42% +$5  +$702          +$465
AINUSD    2h     148  28% +$4  +$531          -$185
HUSD      2h     131  31% +$4  +$481          +$264
PIPPINUSD 1h     187  38% +$2  +$461          +$269
ZECUSD    2h     110  36% +$4  +$444          +$190
RIVERUSD  1h     167  35% +$3  +$434          +$243
TRUMPUSD  2h     161  39% +$2  +$377          +$158
BONKUSD   2h      91  35% +$4  +$351          +$164
BEATUSD   1h     187  33% +$2  +$333           +$82

TOP 10 C 20/20 (hindsight)
              trades  won avg profit without_best_2
symbol    tf
PIUSD     1h     304  39% +$3  +$915          +$572
          2h     140  44% +$4  +$624          +$439
HUSD      2h     124  31% +$5  +$570          +$351
AINUSD    2h     145  27% +$3  +$488          -$202
ZECUSD    2h     105  36% +$5  +$486          +$202
PENGUUSD  2h     200  30% +$2  +$477          +$138
AINUSD    1h     252  28% +$2  +$437          -$227
PIPPINUSD 1h     183  36% +$2  +$425          +$178
TRUMPUSD  2h     153  38% +$2  +$378          +$150
BIDUSD    2h      61  34% +$6  +$357          +$201
```
