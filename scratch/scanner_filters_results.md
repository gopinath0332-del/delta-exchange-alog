# New-coin scanner: which filters fire, and do they help? 2 January 2027

Plan in `scanner_filters_test.py`, fixed before the run. Evidence only; the user decides.

- As configured, without the open-interest filter (no old data), the scanner fires 21 times on 18 coins in 30 months.
- No version is near t 3.8: now 0.23, $10M volume alone 1.26, $500k volume alone 0.79, the three $500k mixes 0.61 or lower.
  The extra filters did not improve on volume alone.
- `min_adr_pct: 8` is called a daily range but is measured on 2h candles: 9.3% of coin-days pass, against 70.7% for a real daily range.
- `require_above_ema20` only lets rising coins through, while shorts made the profit in every version.
- Six versions, about 654 variants tried in total. Coins alone on $10,000; worst fall not measured.

```
231 coins, 5282 coin-days
FILTER PASSES
  volume $10M             5.5% of coin-days,   54 coins at least once
  volume $500k           36.9% of coin-days,  185 coins at least once
  RVOL 2                  9.4% of coin-days,  200 coins at least once
  ADX 25                 61.5% of coin-days,  231 coins at least once
  2h ATR 8% (as coded)    9.3% of coin-days,   82 coins at least once
  daily range 8%         70.7% of coin-days,  198 coins at least once
  above EMA 20           41.2% of coin-days,  231 coins at least once
2h ATR %, spread: {0.5: 3.22, 0.9: 7.71, 0.99: 17.57, 1.0: 53.37} | daily range %: {0.1: 4.0, 0.5: 11.0, 0.9: 25.5}

now: 21 alerts on 18 coins in 30 months: AIA AIOT AIO AKE BANK BLESS BR BTW B DUSK EVAA GRIFFAIN
now                   18 coins   929 trades won 27.6% avg +0.010% of wallet t +0.23 | total +$563, per coin +$31, median -$12, 50% in profit | without best 2 trades -$1,436, best 3 coins -$2,044
   longs 378 won 20% avg -0.068% total -$2,865, shorts 551 won 33% avg +0.063% total +$3,428 | by year {2025: 0.016, 2026: 0.007}

vol 10M: 290 alerts on 54 coins in 30 months: AIA AIOT AIO AKE ARC ASTER BANK BID BILL BLESS BR BTW
vol 10M               54 coins  2923 trades won 30.2% avg +0.030% of wallet t +1.26 | total +$9,826, per coin +$182, median -$86, 44% in profit | without best 2 trades +$7,589, best 3 coins +$358
   longs 1175 won 25% avg -0.015% total -$1,377, shorts 1748 won 34% avg +0.060% total +$11,203 | by year {2025: 0.046, 2026: 0.018}

vol 500k: 1949 alerts on 185 coins in 30 months: 1000BONK 1000FLOKI 1000PEPE 1000SHIB 1000X 1MBABYDOGE AAOIB AAPLB ACT AI16Z AIA AIGENSYN
vol 500k             185 coins 10069 trades won 30.8% avg +0.008% of wallet t +0.79 | total +$9,981, per coin +$54, median -$93, 39% in profit | without best 2 trades +$6,806, best 3 coins -$1,947
   longs 4245 won 26% avg -0.016% total -$6,277, shorts 5824 won 34% avg +0.026% total +$16,258 | by year {2024: -0.043, 2025: 0.026, 2026: -0.008}
TOP 10 (hindsight)
              trades  won   avg  profit without_best_2
symbol    tf                                          
PIUSD     2h      36  56% +$131 +$4,700        +$2,988
ZECUSD    2h      55  38%  +$71 +$3,902        +$1,994
PENGUUSD  2h      53  47%  +$63 +$3,327        +$1,030
BIDUSD    2h      53  38%  +$55 +$2,922        +$1,726
WCTUSD    2h      64  39%  +$32 +$2,028          +$450
SKYAIUSD  2h      60  33%  +$33 +$1,985          +$366
PIPPINUSD 2h      54  30%  +$36 +$1,918          +$427
RIVERUSD  2h      53  34%  +$35 +$1,833          +$791
VINEUSD   2h      54  33%  +$34 +$1,821          +$495
TRUMPUSD  2h      50  36%  +$35 +$1,753          +$144

500k + trend: 1290 alerts on 180 coins in 30 months: 1000BONK 1000FLOKI 1000PEPE 1000SHIB 1000X AAOIB AAPLB ACT AI16Z AIA AIGENSYN AIN
500k + trend         180 coins  9765 trades won 30.8% avg +0.006% of wallet t +0.61 | total +$7,682, per coin +$43, median -$94, 38% in profit | without best 2 trades +$4,544, best 3 coins -$3,933
   longs 4133 won 26% avg -0.018% total -$6,688, shorts 5632 won 34% avg +0.024% total +$14,370 | by year {2024: -0.036, 2025: 0.028, 2026: -0.013}

500k + rest: 42 alerts on 32 coins in 30 months: AI16Z AIA AIOT AIO AKE ARIA AVAAI BANK BLESS BR BTW B
500k + rest           32 coins  1781 trades won 27.8% avg -0.005% of wallet t -0.21 | total -$1,393, per coin -$44, median -$103, 47% in profit | without best 2 trades -$3,392, best 3 coins -$4,060
   longs 742 won 21% avg -0.048% total -$4,065, shorts 1039 won 33% avg +0.026% total +$2,671 | by year {2024: -0.078, 2025: 0.004, 2026: -0.012}

500k + day ADR: 168 alerts on 103 coins in 30 months: 1000X AAOIB ACT AI16Z AIA AIGENSYN AIN AIOT AIO AIXBT AKE ALLO
500k + day ADR       103 coins  5799 trades won 30.5% avg -0.000% of wallet t -0.01 | total -$235, per coin -$2, median -$20, 46% in profit | without best 2 trades -$2,991, best 3 coins -$7,191
   longs 2460 won 26% avg -0.020% total -$5,045, shorts 3339 won 34% avg +0.014% total +$4,809 | by year {2024: 0.014, 2025: 0.021, 2026: -0.024}
TOP 10 (hindsight)
              trades  won  avg  profit without_best_2
symbol    tf                                         
ZECUSD    2h      55  36% +$49 +$2,677          +$881
HUSD      2h      64  25% +$34 +$2,187          -$132
BIDUSD    2h      50  38% +$42 +$2,092        +$1,097
WCTUSD    2h      63  37% +$22 +$1,387           -$57
TRUMPUSD  2h      49  37% +$26 +$1,264          -$323
AIAUSD    2h      23  22% +$48 +$1,113          -$317
AKEUSD    2h      44  20% +$19   +$825          -$373
JUPUSD    2h      63  52% +$12   +$740          +$298
AI16ZUSD  2h      73  25% +$10   +$729          -$166
SWARMSUSD 2h      59  36% +$11   +$676            -$2
```

Update 2 January 2027: the daily range and EMA 20 faults above were fixed the same day, see `docs/coin_scanner_architecture.md`.
