# All Delta coins on all timeframes, live Donchian rules (2 January 2027)

Rules, ranking and marks were fixed before the run; see `donchian_all_coins_test.py`. $1,000 example wallet, after costs.
Every "top 10" is picked after the test, so it is hindsight. The decision is the user's.

| Mark | All timeframes | 1h and 2h only |
|---|---|---|
| 1. Past picks made money in all three later half-years | missed: -47%, +30%, -1% | missed: -72%, +31%, +4% |
| 2. Past picks beat 95% of random tens in two of three | missed: 54%, 98%, 92% | met: 26%, 100%, 98% |
| 3. Adding them improves return and worst fall in both halves (hindsight) | met | met for return and fall at the same size |

- No free coin reaches t 3.8; the best is ZEC 2h with 2.3. Only 5 free coins pass the filters on 1h and 2h.
- 1d gives under 30 trades for every coin, and no coin made money on 12h.
- The live bot supports 3h only when the timeframe is written `180m`. It has no volume limit, so thin coins fill worse live.

```
ALL COINS, 12 months, at least 30 trades
     coins  in_profit  passes_filters  median_profit  halves_corr
tf
1h   260.0      16.92             5.0         -98.96         0.21
2h   227.0      26.43             9.0         -70.21         0.13
3h   219.0      30.14            12.0         -50.47         0.09
4h   198.0      30.30             7.0         -41.45        -0.04
6h   168.0      41.67            10.0         -14.71         0.07
12h   12.0       0.00             0.0         -79.75        -0.24
1d     NaN        NaN             NaN            NaN          NaN

TOP 10 TO ADD, all timeframes (hindsight)
  symbol tf       volume  trades  won avg profit without_best_2  fall   h1   h2   t  long short  cut_by_volume
     ZEC 2h $1,06,71,030     105 38.1 +$4  +$440          +$209   6.5 25.2 15.7 2.3 +$416  +$25            0.0
     LAB 3h    $6,49,654      48 31.2 +$7  +$340           +$45  10.3  3.9 29.7 1.6   -$7 +$348            0.0
 MUBARAK 3h    $2,48,666      78 32.1 +$3  +$268           +$86   4.4  2.0 24.6 1.4 +$174  +$94           50.0
     TAO 6h    $1,42,731      35 45.7 +$6  +$218          +$125   2.7 12.1  8.5 1.9  +$82 +$136            0.0
PIEVERSE 3h   $33,07,919      58 32.8 +$4  +$207           +$79   7.1  2.0 18.9 1.7 +$208   -$1           41.4
    SAGA 1h      $48,977     283 29.0 +$1  +$186           +$15   7.3  8.6  9.6 1.0 +$204  -$18           89.8
      ME 4h      $40,890      63 36.5 +$3  +$179           +$75   4.2 14.0  3.0 1.6   -$1 +$180           81.0
FARTCOIN 3h      $76,914      68 30.9 +$2  +$160           +$29   8.6 15.1  0.6 0.7  +$32 +$127            7.4
     SEI 6h      $63,292      37 37.8 +$4  +$153           +$39   5.1  2.8 12.4 1.5   -$5 +$158           54.1
    BILL 4h    $2,12,573      31 45.2 +$5  +$151           +$60   3.3  3.0 12.1 2.0  +$28 +$123            6.5

TOP 10 TO ADD, 1h and 2h only (hindsight)
    symbol tf       volume  trades  won avg profit without_best_2  fall   h1   h2   t  long short  cut_by_volume
       ZEC 2h $1,06,71,030     105 38.1 +$4  +$440          +$209   6.5 25.2 15.7 2.3 +$416  +$25            0.0
   MUBARAK 2h    $2,48,666     125 24.8 +$2  +$204           +$22  10.7  0.5 19.9 1.7  +$95 +$109           58.4
      SAGA 1h      $48,977     283 29.0 +$1  +$186           +$15   7.3  8.6  9.6 1.0 +$204  -$18           89.8
        ME 2h      $40,890     128 35.9 +$1  +$100           +$52   2.7  7.4  2.6 1.6  +$23  +$77           95.3
1MBABYDOGE 2h       $6,185     140 37.1 +$1   +$91           +$28   1.9  5.3  3.8 1.7   -$2  +$93           97.9

TOP 10 with live coins included (hindsight)
 symbol tf       volume  trades  won avg profit without_best_2  fall   h1   h2   t  long short  cut_by_volume
  RIVER 1h   $65,15,295     199 38.2 +$4  +$713          +$499  17.7 32.7 34.8 2.1  +$81 +$632           12.6
    ZEC 2h $1,06,71,030     105 38.1 +$4  +$440          +$209   6.5 25.2 15.7 2.3 +$416  +$25            0.0
   EVAA 4h $5,56,75,034      61 29.5 +$7  +$405          +$241   4.9 19.5 17.5 3.8 +$302 +$103            0.0
   BEAT 3h    $1,71,268      84 22.6 +$5  +$403           +$24  16.7 23.0 11.5 0.9 +$291 +$112            0.0
      H 3h    $5,30,010      71 29.6 +$5  +$378          +$187   7.7 25.1 10.3 1.6 +$205 +$172            0.0
    WLD 2h    $1,05,451     116 39.7 +$3  +$367          +$241   4.9 22.8 12.1 2.3 +$128 +$239           53.4
  SKYAI 2h $1,12,92,747      80 28.7 +$4  +$358          +$147   7.9  3.8 30.9 2.0  +$60 +$298            2.5
    LAB 3h    $6,49,654      48 31.2 +$7  +$340           +$45  10.3  3.9 29.7 1.6   -$7 +$348            0.0
   AIOT 2h    $7,72,423      72 26.4 +$4  +$318          +$114  16.1 15.3 13.6 1.1 +$144 +$173           34.7
MUBARAK 3h    $2,48,666      78 32.1 +$3  +$268           +$86   4.4  2.0 24.6 1.4 +$174  +$94           50.0

CHECK: the same rule in the past, held for the next 6 months
all timeframes  from 2025-07-01: picks -47% worst fall 56%, 3 of 10 coins in profit | random tens average -47%, fall 55%, picks beat 54% | DOGE/4h +7% BB/4h +2% XRP/2h -4% POL/3h -7% XAI/3h -14% ADA/2h -6% SUI/4h -4% WLD/3h +4% HBAR/6h -5% ALGO/2h -6%
all timeframes  from 2026-01-01: picks +30% worst fall 33%, 5 of 10 coins in profit | random tens average -24%, fall 45%, picks beat 98% | PI/1h +8% BID/2h +2% BB/4h -7% PENGU/2h +20% ARC/1h -10% BIO/2h -0% WCT/1h -13% TRUMP/2h +7% GOAT/3h -8% IP/4h +22%
all timeframes  from 2026-07-01: picks -1% worst fall 38%, 4 of 10 coins in profit | random tens average -30%, fall 42%, picks beat 92% | H/2h -7% ZEC/2h +16% PENGU/2h -5% WLD/2h +12% AIN/3h -10% PIPPIN/1h -4% PI/2h +7% TAO/4h -2% ENA/4h +3% SOLV/6h -1%
1h and 2h       from 2025-07-01: picks -72% worst fall 79%, 0 of 10 coins in profit | random tens average -60%, fall 67%, picks beat 26% | XRP/2h -4% ADA/2h -6% ALGO/2h -6% SAGA/2h -13% TIA/2h -10% LINK/2h -7% DOT/2h -10% WIF/2h -29% BONK/2h -3% EIGEN/2h -5%
1h and 2h       from 2026-01-01: picks +31% worst fall 31%, 7 of 10 coins in profit | random tens average -43%, fall 56%, picks beat 100% | PI/1h +8% BID/2h +2% PENGU/2h +20% ARC/1h -10% BIO/2h -0% WCT/1h -13% TRUMP/2h +7% ENA/2h +3% POPCAT/2h +4% CAKE/2h +0%
1h and 2h       from 2026-07-01: picks +4% worst fall 25%, 5 of 10 coins in profit | random tens average -46%, fall 54%, picks beat 98% | H/2h -7% ZEC/2h +16% PENGU/2h -5% WLD/2h +12% PIPPIN/1h -4% AIN/1h -20% PI/2h +7% ENA/2h +9% TRUMP/2h +7% DEEP/2h -1%

ADDED TO THE LIVE PORTFOLIO ($1,000, hindsight)
live 12                    year +683% fall 20.8% no margin 0 | H1 +262% fall 20.8% no margin 0 | H2 +177% fall 20.4% no margin 0
+ 10, same size each       year +2077% fall 16.4% no margin 0 | H1 +576% fall 16.4% no margin 0 | H2 +484% fall 16.7% no margin 0
+ 10, all sizes x 12/22    year +752% fall 10.7% no margin 0 | H1 +215% fall 10.7% no margin 0 | H2 +283% fall 10.0% no margin 0
+ 10 of 1h/2h, same size   year +1129% fall 17.0% no margin 0 | H1 +402% fall 17.0% no margin 0 | H2 +268% fall 20.3% no margin 0
+ 10 of 1h/2h, x 12/22     year +471% fall 11.0% no margin 0 | H1 +174% fall 10.8% no margin 0 | H2 +171% fall 11.8% no margin 0

MARKS 1 and 2: all timeframes [False, np.False_] | 1h and 2h [False, np.True_]
```
