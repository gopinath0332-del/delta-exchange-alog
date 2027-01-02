# Donchian with the live settings of 1 January 2027: detailed backtest

Long entry 9 / exit 9, short entry 9 / exit 20, all other rules live. See `donchian_live_report.py` for data and marks.
Example wallet $1,000. Returns of the live ten rest on coins picked with hindsight, and the bands were picked on the same year.
"pct" and "avg ... of wallet" are % of the wallet at entry. Worst falls are on closed trades. The decision is the user's.

| Mark | Result |
|---|---|
| Live ten: average trade above zero | met: +0.160% of wallet |
| Live ten: t by entry month at least 3.8 | met: 4.50 (counting each trade alone: 3.69) |
| Live ten: profit in both halves | met: +262% and +149%, each from $1,000 |
| Live ten: profit without the best 2 trades | met: +$5,194 |
| Random portfolios: profit on average in 2025 and 2026 | missed: -83% and -73% |

```
RULES {'trade_mode': 'Both', 'enter_period': 9, 'exit_period': 9, 'short_exit_period': 20, 'atr_period': 16, 'atr_mult_tp': 6.0, 'atr_mult_trail': 2.0, 'trail_stop_on_raw_close': True, 'enable_partial_tp': True, 'partial_pct': 0.5, 'bars_per_day': 24, 'min_long_days': 0, 'ema_length': 100, 'ema_source': 'close', 'historical_days': 90, 'stop_loss_pct': 0.25, 'pnl_exit_pct': None, 'enable_profit_milestones': False}

===== LIVE TEN =====
FIRST HALF   +261.6% (+$2,616) worst fall 20.8% | 585 trades won 33.7% avg +$4 = +0.245% of wallet | t 6.07 by month 3.17 by trade | profit factor 1.53 | without best 2 +$2,108
SECOND HALF  +149.3% (+$1,493) worst fall 20.4% | 783 trades won 35.1% avg +$2 = +0.137% of wallet | t 2.43 by month 2.28 by trade | profit factor 1.29 | without best 2 +$1,176
YEAR         +602.6% (+$6,026) worst fall 20.8% | 1368 trades won 34.5% avg +$4 = +0.160% of wallet | t 4.50 by month 3.69 by trade | profit factor 1.35 | without best 2 +$5,194
sides: longs 636 won 31% avg +0.149% total +$1,724, shorts 732 won 37% avg +0.169% total +$4,302
deepest fall 2026-03-30 08:00:00 to 2026-04-09 14:00:00, back at 2026-04-23 15:00:00
avg win +$50 (+1.66%) avg loss -$19 (-0.63%) best +15.84% worst -1.87% | hours held: median 20, wins 52, losses 11 | longest losing run 15
funding paid +$71, entries 1368, cut by volume 601, too thin 0, no margin 0, biggest margin in use $1,491

EXITS
                    exits   won  avg   total
side  why
LONG  CHANNEL EXIT     83   47%  +$9   +$707
      CLOSED            5   60% +$28   +$139
      FIXED SL        239    0% -$27 -$6,447
      PARTIAL         135  100% +$36 +$4,904
      TRAIL STOP      309   46%  +$8 +$2,419
SHORT CHANNEL EXIT      7   71% +$24   +$167
      CLOSED            1    0%  -$6     -$6
      FIXED SL        272    0% -$22 -$6,026
      PARTIAL         128  100% +$34 +$4,345
      TRAIL STOP      452   58% +$13 +$5,823

BY ENTRY MONTH
         trades  won   pct  profit
entry
2025-12      16  12%  -5.9    -$58
2026-01      82  35%  24.7   +$230
2026-02      74  41%  25.1   +$308
2026-03      87  36%  16.7   +$239
2026-04      94  31%  13.3   +$215
2026-05     115  34%  26.8   +$549
2026-06     117  32%  42.6 +$1,132
2026-07     122  33%   3.1    +$55
2026-08     144  38%  15.3   +$561
2026-09     134  35%  -2.8   -$135
2026-10     138  38%   9.6   +$381
2026-11     140  33%  30.6 +$1,393
2026-12     105  34%  19.5 +$1,156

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
without the best 1 coins: +367%, worst fall 23.7%
without the best 2 coins: +270%, worst fall 23.7%
without the best 3 coins: +193%, worst fall 18.3%
together with EMA + Supertrend (ENA, SUI): +683%, worst fall 20.8%
before all costs: +1023%, average trade +0.194% of wallet
slippage x1.5: +480%, worst fall 21.6%
slippage x2.0: +361%, worst fall 22.1%

===== RANDOM PORTFOLIOS =====
         ret    fall   trades     won    avg     long    short
        mean    mean     mean    mean   mean     mean     mean
year
2025 -82.793  87.852  1738.06  31.847 -0.082 -525.796 -302.130
2026 -73.373  82.450  1580.76  29.467 -0.080 -393.030 -340.701
      count  mean   std   min   25%   50%   75%   max
year
2025  100.0 -82.8  14.3 -96.5 -92.9 -87.4 -78.0 -18.1
2026  100.0 -73.4  16.7 -97.2 -86.1 -77.8 -64.8 -18.1
in profit {2025: 0.0, 2026: 0.0}

===== ALL COINS, each alone =====
1h: 88531 trades 286 coins won 30.2% avg -0.0526% t -6.45 coins in profit 19% | longs 39486 won 28% avg -0.079% total -$26,679, shorts 49045 won 32% avg -0.031% total -$13,116 | by year {2025: -0.0526, 2026: -0.0525}
2h: 44144 trades 286 coins won 31.2% avg -0.0346% t -1.63 coins in profit 32% | longs 18864 won 27% avg -0.075% total -$13,234, shorts 25280 won 34% avg -0.005% total -$724 | by year {2025: -0.0117, 2026: -0.0495}

TOP 10 (hindsight)
             trades  won avg  profit without_best_2
symbol   tf
PIUSD    1h     383  40% +$3 +$1,059          +$813
         2h     165  43% +$5   +$772          +$583
RIVERUSD 1h     199  38% +$4   +$713          +$499
ZECUSD   2h     131  37% +$5   +$712          +$457
WLDUSD   2h     232  39% +$3   +$663          +$471
PENGUUSD 2h     235  36% +$3   +$654          +$392
AINUSD   2h     177  29% +$3   +$572          -$132
HUSD     2h     169  28% +$3   +$565          +$274
BIDUSD   2h      67  36% +$8   +$508          +$337
TRUMPUSD 2h     197  37% +$2   +$468          +$243
```
