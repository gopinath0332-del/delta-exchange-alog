# 12-month top 10 against the live ten, one shared $1,000 wallet each (2 January 2027)

Plan and marks were fixed before the run; see `donchian_top10_portfolio.py`. Example wallets, after costs.
The top 10 was ranked on the same year (YEAR, HALF 1, HALF 2), so those rows favour it. BEFORE was not used for the ranking,
but only five coins of each list traded then. The decision is the user's.

```

===== YEAR =====
LIVE TEN                +$6,026 (+603%) worst fall 20.8% | 10 coins 1368 trades won 34.5% avg +$4 = +0.160% of wallet | profit factor 1.35 | t 4.50 | without best 2 +$5,194 | cut by volume 601, no margin 0
TOP 10                 +$15,499 (+1550%) worst fall 16.1% | 10 coins 1162 trades won 32.7% avg +$13 = +0.279% of wallet | profit factor 1.66 | t 4.52 | without best 2 +$10,265 | cut by volume 425, no margin 0
live, timeframes only   +$9,551 (+955%) worst fall 21.4% | 10 coins 1210 trades won 35.5% avg +$8 = +0.215% of wallet | profit factor 1.55 | t 5.10 | without best 2 +$8,357 | cut by volume 548, no margin 0
live, coins only       +$10,604 (+1060%) worst fall 23.3% | 10 coins 1320 trades won 32.0% avg +$8 = +0.217% of wallet | profit factor 1.47 | t 4.53 | without best 2 +$6,750 | cut by volume 495, no margin 0

===== HALF 1 =====
LIVE TEN                +$2,616 (+262%) worst fall 20.8% | 9 coins 585 trades won 33.7% avg +$4 = +0.245% of wallet | profit factor 1.53 | t 6.07 | without best 2 +$2,108 | cut by volume 169, no margin 0
TOP 10                  +$3,834 (+383%) worst fall 16.1% | 9 coins 539 trades won 34.0% avg +$7 = +0.329% of wallet | profit factor 1.67 | t 5.15 | without best 2 +$3,200 | cut by volume 115, no margin 0
live, timeframes only   +$3,137 (+314%) worst fall 21.4% | 9 coins 534 trades won 34.8% avg +$6 = +0.296% of wallet | profit factor 1.68 | t 8.11 | without best 2 +$2,555 | cut by volume 148, no margin 0
live, coins only        +$3,187 (+319%) worst fall 16.3% | 9 coins 590 trades won 32.9% avg +$5 = +0.273% of wallet | profit factor 1.53 | t 5.06 | without best 2 +$2,577 | cut by volume 138, no margin 0

===== HALF 2 =====
LIVE TEN                +$1,493 (+149%) worst fall 20.4% | 10 coins 783 trades won 35.1% avg +$2 = +0.137% of wallet | profit factor 1.29 | t 2.43 | without best 2 +$1,176 | cut by volume 250, no margin 0
TOP 10                  +$3,432 (+343%) worst fall 15.5% | 10 coins 623 trades won 31.6% avg +$6 = +0.289% of wallet | profit factor 1.64 | t 2.58 | without best 2 +$2,268 | cut by volume 154, no margin 0
live, timeframes only   +$2,556 (+256%) worst fall 14.9% | 10 coins 676 trades won 36.1% avg +$4 = +0.211% of wallet | profit factor 1.51 | t 3.24 | without best 2 +$2,121 | cut by volume 221, no margin 0
live, coins only        +$2,095 (+209%) worst fall 25.2% | 10 coins 730 trades won 31.2% avg +$3 = +0.193% of wallet | profit factor 1.40 | t 2.33 | without best 2 +$1,229 | cut by volume 181, no margin 0

===== BEFORE =====
LIVE TEN                  +$322 (+32%) worst fall 10.5% | 5 coins 191 trades won 31.4% avg +$2 = +0.166% of wallet | profit factor 1.25 | t 1.80 | without best 2 +$20 | cut by volume 24, no margin 0
TOP 10                    +$637 (+64%) worst fall 17.2% | 5 coins 194 trades won 32.0% avg +$3 = +0.283% of wallet | profit factor 1.49 | t 1.72 | without best 2 +$313 | cut by volume 26, no margin 0
live, timeframes only     +$331 (+33%) worst fall 10.9% | 5 coins 174 trades won 32.2% avg +$2 = +0.186% of wallet | profit factor 1.28 | t 1.42 | without best 2 +$29 | cut by volume 23, no margin 0
live, coins only          +$636 (+64%) worst fall 16.2% | 5 coins 211 trades won 31.3% avg +$3 = +0.259% of wallet | profit factor 1.46 | t 2.02 | without best 2 +$312 | cut by volume 27, no margin 0

LIVE TEN, YEAR: longs 636 won 31% avg +0.149% total +$1,724, shorts 732 won 37% avg +0.169% total +$4,302
             trades  won  avg  profit without_best_2
symbol   tf                                         
RIVERUSD 1h     199  38%  +$7 +$1,457          +$818
AIOTUSD  2h      72  26% +$13   +$939          +$106
BEATUSD  1h     236  32%  +$4   +$855          +$307
SOXLBUSD 1h     107  47%  +$8   +$812          +$329
HUSD     2h     115  29%  +$6   +$669          +$158
SKYAIUSD 1h     160  31%  +$3   +$531            +$8
WLDUSD   2h     116  40%  +$4   +$495          +$203
KITEUSD  2h     125  39%  +$3   +$388            -$5
PIUSD    2h      99  40%  +$3   +$311          +$150
EVAAUSD  2h     139  24%  -$3   -$430          -$887

TOP 10, YEAR: longs 535 won 32% avg +0.429% total +$10,214, shorts 627 won 33% avg +0.152% total +$5,285
             trades  won  avg  profit without_best_2
symbol   tf                                         
BTWUSD   1h      47  30% +$64 +$2,995          +$940
AINUSD   2h     131  27% +$18 +$2,362        -$1,569
RIVERUSD 1h     199  38% +$11 +$2,125          +$971
EVAAUSD  4h      61  30% +$26 +$1,574          +$858
ZECUSD   2h     105  38% +$13 +$1,383          +$344
HUSD     2h     115  29% +$12 +$1,326          +$182
SKYAIUSD 2h      80  29% +$14 +$1,122            +$3
BEATUSD  1h     236  32%  +$4 +$1,044          +$433
AIOTUSD  2h      72  26% +$14   +$984          -$179
WLDUSD   2h     116  40%  +$5   +$584          +$199

BY ENTRY MONTH, sum of trade results in % of wallet
         LIVE TEN  TOP 10  difference
entry                                
2025-12      -5.9    -2.5         3.4
2026-01      24.7    25.2         0.5
2026-02      25.1    32.2         7.2
2026-03      16.7    11.8        -4.9
2026-04      13.3    50.2        36.9
2026-05      26.8    26.2        -0.6
2026-06      42.6    34.5        -8.1
2026-07       3.1     5.7         2.7
2026-08      15.3    37.9        22.6
2026-09      -2.8   -14.9       -12.2
2026-10       9.6    66.1        56.6
2026-11      30.6    26.3        -4.3
2026-12      19.5    25.8         6.3

t of the monthly difference 1.50, top 10 better in 8 of 13 months
MARKS [True, True, True, False]
```
