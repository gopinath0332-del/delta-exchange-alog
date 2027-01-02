# Adding newly listed coins with good volume: results, 2 January 2027

Question: should newly listed Delta coins with good volume join the Donchian portfolio? The plan and pass marks were fixed in
`new_listings_test.py` before the run. This is evidence; the user decides.

**Rule tested:** 30 days after the first trade, a coin joins if it traded at least $500k a day on days 16 to 30. It is traded
on 2h with the live rules for 180 days. Coins first traded from 1 July 2024, data to 25 December 2026, delisted coins included.
Fees, slippage, funding and the 5% of volume limit are included.

**Two wallet sizes.** The plan used a $1,000 example wallet. That run is distorted: the smallest order (2 contracts) is above
the 7% margin cap on 20 entries (AKE 19, LAB 1), and one AKE trade made 178% of the wallet. The $10,000 run was added
afterwards for this reason; it has no such entry. Larger orders meet the volume limit more often.

## Pass marks (main version: 2h, $500k a day; 98 coins, 72 with the full 180 days, 5,246 trades, 31.0% won)

| Mark | $1,000 wallet (planned) | $10,000 wallet (added) |
| :--- | :--- | :--- |
| 1. Average trade above zero after costs | +0.020% of wallet: met | +0.023%: met |
| 2. t at least 3.8 | 0.69: missed | 1.74: missed |
| 3. In profit in both halves | +$1,706, then -$497: missed | +$7,992, then +$4,809: met |
| 4. In profit without its best 3 coins | -$31: missed | +$1,879: met |
| 5. Beats 95% of random older coins, same volume | 100% of draws: met | 100% of draws: met |
| 6. All 6 versions above zero | 2h $200k and all 1h below: missed | 1h $200k below: missed |

Dollar totals add up 98 separate wallets. They are not what one account would earn.

## For
- New coins did better than older coins with the same volume, and than thin new coins, in all 6 versions and at both sizes.
- On 2h the result rises with the volume limit ($10,000 wallet): +0.010%, +0.023%, +0.039% a trade for $200k, $500k, $1M.

## Against
- t 1.74 is well below 3.8: with about 648 variants tried, this can be luck.
- **One $10,000 wallet with at most 10 new coins lost money:** 2h -31% (worst fall 60.8%), 1h -91%, 2h $1M -21% (55.4%).
  Slots let in 40 of the 98 coins, and those averaged -0.008% a trade. Only 2025 and 2026 apart: -16% and -15%.
  ($1,000 wallet: 2h -63%, distorted.)
- Without the coins that are live today, the average trade is +0.006% (t 0.38).
- Three new-coin slots next to the live ten ($1,000, no oversized coin): return +1550% -> +1213%, worst fall 16.1% -> 27.3%;
  with total risk held constant +697% and 24.0%. The ten were picked with hindsight, so this favours them.

## Limits
- The 2h $1M details were added after the first run because that version came out best: not evidence.
- The comparison with older coins treats trades as independent; coins move together, so "100%" overstates the certainty.
- Only 16 tokenised stocks and commodities were old enough (416 trades, average -0.036% at $10,000); most listings of
  autumn 2026 are of this kind.
- 26 picked coins have less than 180 days of data. Nothing after 25 December 2026 was tested. Worst fall is on closed trades.
- Mostly a falling market, which flatters shorts.

## Full output, $10,000 wallet
```
231 coins listed since July 2024, 230 with 30 days of history
HARNESS ZEC 2h 105 trades +$440 (donchian_top10_results.md: see ZEC row)

===== 1h, $2,00,000 a day =====
140 picked, 99 with the full 180 days
NEW, good volume     140 coins 14845 trades won 31.0% avg -0.003% of wallet t -0.53 | total -$4,900, per coin -$35, median -$104, 39% in profit | without best 2 trades -$7,785, best 3 coins -$11,778
NEW, thin             90 coins  9228 trades won 30.8% avg -0.010% of wallet t -4.53 | total -$9,118, per coin -$101, median -$49, 32% in profit | without best 2 trades -$10,241, best 3 coins -$10,208
OLDER, same volume    140 windows, 39 older coins to choose from: new -0.004%, older average -0.050%, new beats 100% of 200 draws

===== 1h, $5,00,000 a day =====
98 picked, 72 with the full 180 days
NEW, good volume      98 coins 10366 trades won 31.2% avg +0.003% of wallet t +0.35 | total +$2,724, per coin +$28, median -$88, 44% in profit | without best 2 trades -$160, best 3 coins -$4,153
NEW, thin            132 coins 13707 trades won 30.8% avg -0.012% of wallet t -3.44 | total -$16,742, per coin -$127, median -$71, 30% in profit | without best 2 trades -$18,719, best 3 coins -$19,149
OLDER, same volume    98 windows, 27 older coins to choose from: new +0.002%, older average -0.068%, new beats 100% of 200 draws

===== 1h, $10,00,000 a day =====
67 picked, 52 with the full 180 days
NEW, good volume      67 coins  7181 trades won 31.1% avg +0.009% of wallet t +0.83 | total +$6,182, per coin +$92, median -$87, 48% in profit | without best 2 trades +$3,298, best 3 coins -$695
NEW, thin            163 coins 16892 trades won 30.9% avg -0.012% of wallet t -3.57 | total -$20,201, per coin -$124, median -$78, 31% in profit | without best 2 trades -$22,177, best 3 coins -$23,112
OLDER, same volume    67 windows, 18 older coins to choose from: new +0.007%, older average -0.077%, new beats 100% of 200 draws

===== 2h, $2,00,000 a day =====
140 picked, 99 with the full 180 days
NEW, good volume     140 coins  7544 trades won 30.7% avg +0.010% of wallet t +0.85 | total +$8,283, per coin +$59, median -$16, 49% in profit | without best 2 trades +$5,156, best 3 coins -$2,639
NEW, thin             90 coins  4737 trades won 33.1% avg -0.010% of wallet t -1.65 | total -$4,556, per coin -$51, median -$28, 40% in profit | without best 2 trades -$5,402, best 3 coins -$6,430
OLDER, same volume    140 windows, 39 older coins to choose from: new +0.010%, older average -0.044%, new beats 100% of 200 draws

===== 2h, $5,00,000 a day =====
98 picked, 72 with the full 180 days
NEW, good volume      98 coins  5246 trades won 31.0% avg +0.023% of wallet t +1.74 | total +$12,801, per coin +$131, median +$87, 58% in profit | without best 2 trades +$9,933, best 3 coins +$1,879
NEW, thin            132 coins  7035 trades won 32.1% avg -0.013% of wallet t -2.14 | total -$9,074, per coin -$69, median -$47, 36% in profit | without best 2 trades -$12,201, best 3 coins -$12,862
OLDER, same volume    98 windows, 27 older coins to choose from: new +0.023%, older average -0.058%, new beats 100% of 200 draws

===== 2h, $10,00,000 a day =====
67 picked, 52 with the full 180 days
NEW, good volume      67 coins  3627 trades won 31.0% avg +0.039% of wallet t +2.77 | total +$14,885, per coin +$222, median +$125, 63% in profit | without best 2 trades +$12,232, best 3 coins +$4,068
NEW, thin            163 coins  8654 trades won 31.9% avg -0.013% of wallet t -1.96 | total -$11,158, per coin -$68, median -$44, 39% in profit | without best 2 trades -$14,285, best 3 coins -$16,427
OLDER, same volume    67 windows, 18 older coins to choose from: new +0.039%, older average -0.065%, new beats 100% of 200 draws

SMALLEST ORDER above the 7% margin cap on a $10,000 wallet: 0 entries, {}

===== MAIN VERSION IN DETAIL =====
longs 2207 won 26% avg +0.010% total +$2,611, shorts 3039 won 35% avg +0.032% total +$10,190
year 2024: 2 coins 7 trades avg +0.689% total +$480
year 2025: 55 coins 2679 trades avg +0.027% total +$7,512
year 2026: 66 coins 2560 trades avg +0.017% total +$4,809
half 2026: 66 coins 2560 trades avg +0.017% total +$4,809
half before 2026: 55 coins 2686 trades avg +0.029% total +$7,992
kind crypto: 82 coins 4830 trades avg +0.028% total +$14,272
kind tokenised stock/commodity: 16 coins 416 trades avg -0.036% total -$1,471
without live ten      91 coins  4887 trades won 31.0% avg +0.006% of wallet t +0.38 | total +$3,101, per coin +$34, median +$43, 55% in profit | without best 2 trades +$452, best 3 coins -$4,920
live coins picked by the rule: ['AINUSD', 'AIOTUSD', 'BTWUSD', 'EVAAUSD', 'RIVERUSD', 'SKYAIUSD', 'ZECUSD']
TOP 10 (hindsight)
              trades  won   avg  profit without_best_2
symbol    tf                                          
ZECUSD    2h      53  42%  +$86 +$4,565        +$2,026
PIUSD     2h      36  53% +$115 +$4,125        +$2,469
PENGUUSD  2h      55  42%  +$41 +$2,232           -$21
RIVERUSD  2h      45  38%  +$47 +$2,127        +$1,075
BIDUSD    2h      54  31%  +$31 +$1,663          +$702
SOXLBUSD  2h      44  41%  +$36 +$1,603          +$596
PIPPINUSD 2h      59  25%  +$22 +$1,289          -$203
TRUMPUSD  2h      50  36%  +$24 +$1,219          -$368
AIAUSD    2h      14  29%  +$86 +$1,204          -$226
AIOTUSD   2h      54  28%  +$18   +$994          -$220
WORST 5
             trades  won  avg  profit without_best_2
symbol   tf                                         
SLVONUSD 2h      55  31% -$19 -$1,020        -$1,497
ZORAUSD  2h      71  24% -$15 -$1,088        -$1,537
CROSSUSD 2h      63  24% -$18 -$1,124        -$1,342
SPCXXUSD 2h      46  28% -$31 -$1,432        -$1,969
MUSD     2h      67  21% -$33 -$2,234        -$2,918
TOP 10 of 1h and 2h (hindsight)
             trades  won   avg  profit without_best_2
symbol   tf                                          
ZECUSD   2h      53  42%  +$86 +$4,565        +$2,026
PIUSD    2h      36  53% +$115 +$4,125        +$2,469
SKYAIUSD 1h     116  35%  +$21 +$2,430        +$1,121
RIVERUSD 1h      97  38%  +$24 +$2,320        +$1,223
PENGUUSD 2h      55  42%  +$41 +$2,232           -$21
LABUSD   1h     101  31%  +$21 +$2,127          +$360
RIVERUSD 2h      45  38%  +$47 +$2,127        +$1,075
PIUSD    1h      90  44%  +$23 +$2,048        +$1,084
AKEUSD   1h      78  18%  +$25 +$1,942          -$296
BTWUSD   1h      30  30%  +$59 +$1,765          +$274

===== ONE $10,000 WALLET, at most 10 new coins =====
1h all, 40 coins                  -$9,129 (-91%) worst fall 91.8% | 40 coins 4335 trades won 29.1% avg -0.049% t -3.10 | without best 2 -$10,794 | cut by volume 3017, no margin 0
   longs 1969 won 25% avg -0.091% total -$4,800, shorts 2366 won 33% avg -0.014% total -$4,329
1h 2025, 40 coins                 -$6,471 (-65%) worst fall 67.2% | 20 coins 2268 trades won 29.9% avg -0.040% t -2.25 | without best 2 -$8,137 | cut by volume 1791, no margin 0
1h 2026, 40 coins                 -$2,897 (-29%) worst fall 48.2% | 29 coins 2067 trades won 28.2% avg -0.013% t -0.72 | without best 2 -$4,549 | cut by volume 1554, no margin 0
2h all, 40 coins                  -$3,140 (-31%) worst fall 60.8% | 40 coins 2175 trades won 29.4% avg -0.008% t -0.38 | without best 2 -$5,765 | cut by volume 1423, no margin 0
   longs 912 won 25% avg -0.022% total -$1,809, shorts 1263 won 33% avg +0.002% total -$1,331
2h 2025, 40 coins                 -$1,595 (-16%) worst fall 48.2% | 20 coins 1116 trades won 29.9% avg -0.005% t -0.14 | without best 2 -$4,220 | cut by volume 764, no margin 0
2h 2026, 40 coins                 -$1,534 (-15%) worst fall 35.3% | 29 coins 1059 trades won 28.9% avg -0.009% t -0.34 | without best 2 -$3,107 | cut by volume 694, no margin 0

===== ADDED AFTER THE FIRST RUN: 2h, $1M =====
longs 1516 won 26% avg +0.014% total +$2,270, shorts 2111 won 35% avg +0.057% total +$12,615
2026                  45 coins  1807 trades won 30.3% avg +0.041% of wallet t +2.45 | total +$7,856, per coin +$175, median +$108, 58% in profit | without best 2 trades +$5,202, best 3 coins +$689
before 2026           38 coins  1820 trades won 31.7% avg +0.037% of wallet t +1.58 | total +$7,029, per coin +$185, median +$111, 63% in profit | without best 2 trades +$4,928, best 3 coins +$22
without live ten      60 coins  3268 trades won 30.9% avg +0.016% of wallet t +0.95 | total +$5,185, per coin +$86, median +$94, 58% in profit | without best 2 trades +$2,981, best 3 coins -$2,206
2h $1M all, 39 coins              -$2,118 (-21%) worst fall 55.4% | 39 coins 2071 trades won 28.9% avg -0.001% t -0.04 | without best 2 -$4,050 | cut by volume 1262, no margin 0
2h $1M 2025, 39 coins             -$1,261 (-13%) worst fall 46.6% | 20 coins 1030 trades won 29.2% avg +0.000% t +0.00 | without best 2 -$3,193 | cut by volume 639, no margin 0
2h $1M 2026, 39 coins             -$853 (-9%) worst fall 29.4% | 29 coins 1041 trades won 28.5% avg -0.001% t -0.04 | without best 2 -$2,526 | cut by volume 646, no margin 0

===== INFO: LIVE TEN PLUS 3 NEW-COIN SLOTS (ten picked with hindsight) =====
slots: ['PIPPINUSD', 'MONUSD', 'XMRUSD', 'ALLOUSD', 'VELVETUSD', 'NBISBUSD']
live ten                          +$15,499 (+1550%) worst fall 16.1% | 10 coins 1162 trades won 32.7% avg +0.279% t +4.52 | without best 2 +$10,265 | cut by volume 425, no margin 0
+ 3 slots, same size              +$12,133 (+1213%) worst fall 27.3% | 16 coins 1538 trades won 31.7% avg +0.198% t +4.67 | without best 2 +$8,313 | cut by volume 599, no margin 0
+ 3 slots, all sizes x 10/13      +$6,972 (+697%) worst fall 24.0% | 16 coins 1538 trades won 31.7% avg +0.156% t +4.59 | without best 2 +$5,031 | cut by volume 465, no margin 0

MARKS [True, False, True, True, True, False]

RECENT: listed in the last 210 days, $500k a day or more over the last 15 days (not a recommendation)
  BTW        first trade 2026-10-01     $71,82,462 a day LIVE
  ANTB       first trade 2026-11-20     $54,11,876 a day (stock/commodity token)
  SILVER     first trade 2026-12-09     $43,28,115 a day (stock/commodity token)
  QQQB       first trade 2026-11-16     $34,69,519 a day (stock/commodity token)
  SNDKB      first trade 2026-07-09     $28,41,085 a day (stock/commodity token)
  NVDAB      first trade 2026-11-16     $24,68,093 a day (stock/commodity token)
  AKE        first trade 2026-07-22     $22,76,395 a day
  BR         first trade 2026-10-08     $15,00,205 a day
  SNXXB      first trade 2026-10-29     $11,75,048 a day (stock/commodity token)
  SOXLB      first trade 2026-07-09     $11,51,410 a day (stock/commodity token)
  MUB        first trade 2026-07-09     $11,46,416 a day (stock/commodity token)
  SPYB       first trade 2026-11-16      $7,20,576 a day (stock/commodity token)
  TSLAB      first trade 2026-11-16      $6,76,831 a day (stock/commodity token)
  AVGOB      first trade 2026-10-13      $6,52,105 a day (stock/commodity token)
  CAP        first trade 2026-10-08      $6,00,131 a day
  TQQQB      first trade 2026-10-29      $5,83,720 a day (stock/commodity token)
  MRNAB      first trade 2026-10-13      $5,75,872 a day (stock/commodity token)
  OIL        first trade 2026-09-30      $5,32,049 a day (stock/commodity token)
```

## Full output, $1,000 wallet
```
231 coins listed since July 2024, 230 with 30 days of history
HARNESS ZEC 2h 105 trades +$440 (donchian_top10_results.md: see ZEC row)

===== 1h, $2,00,000 a day =====
140 picked, 99 with the full 180 days
NEW, good volume     140 coins 14845 trades won 31.0% avg -0.040% of wallet t -3.00 | total -$5,732, per coin -$41, median -$59, 36% in profit | without best 2 trades -$6,291, best 3 coins -$6,777
NEW, thin             90 coins  9228 trades won 30.8% avg -0.046% of wallet t -7.32 | total -$4,084, per coin -$45, median -$37, 27% in profit | without best 2 trades -$4,437, best 3 coins -$4,329
OLDER, same volume    140 windows, 39 older coins to choose from: new -0.040%, older average -0.086%, new beats 100% of 200 draws

===== 1h, $5,00,000 a day =====
98 picked, 72 with the full 180 days
NEW, good volume      98 coins 10366 trades won 31.2% avg -0.031% of wallet t -1.87 | total -$3,111, per coin -$32, median -$50, 37% in profit | without best 2 trades -$3,670, best 3 coins -$4,134
NEW, thin            132 coins 13707 trades won 30.8% avg -0.050% of wallet t -7.02 | total -$6,704, per coin -$51, median -$39, 29% in profit | without best 2 trades -$7,088, best 3 coins -$7,159
OLDER, same volume    98 windows, 27 older coins to choose from: new -0.031%, older average -0.094%, new beats 100% of 200 draws

===== 1h, $10,00,000 a day =====
67 picked, 52 with the full 180 days
NEW, good volume      67 coins  7181 trades won 31.2% avg -0.021% of wallet t -1.14 | total -$1,492, per coin -$22, median -$16, 42% in profit | without best 2 trades -$2,051, best 3 coins -$2,515
NEW, thin            163 coins 16892 trades won 30.9% avg -0.051% of wallet t -6.44 | total -$8,324, per coin -$51, median -$40, 28% in profit | without best 2 trades -$8,707, best 3 coins -$8,984
OLDER, same volume    67 windows, 18 older coins to choose from: new -0.022%, older average -0.094%, new beats 100% of 200 draws

===== 2h, $2,00,000 a day =====
140 picked, 99 with the full 180 days
NEW, good volume     140 coins  7544 trades won 30.7% avg -0.001% of wallet t -0.04 | total +$87, per coin +$1, median -$5, 47% in profit | without best 2 trades -$511, best 3 coins -$1,153
NEW, thin             90 coins  4737 trades won 33.1% avg -0.023% of wallet t -1.20 | total -$1,029, per coin -$11, median -$10, 47% in profit | without best 2 trades -$1,378, best 3 coins -$1,727
OLDER, same volume    140 windows, 39 older coins to choose from: new -0.002%, older average -0.055%, new beats 100% of 200 draws

===== 2h, $5,00,000 a day =====
98 picked, 72 with the full 180 days
NEW, good volume      98 coins  5246 trades won 31.0% avg +0.020% of wallet t +0.69 | total +$1,209, per coin +$12, median +$4, 52% in profit | without best 2 trades +$610, best 3 coins -$31
NEW, thin            132 coins  7035 trades won 32.1% avg -0.032% of wallet t -1.70 | total -$2,151, per coin -$16, median -$13, 43% in profit | without best 2 trades -$2,536, best 3 coins -$2,914
OLDER, same volume    98 windows, 27 older coins to choose from: new +0.019%, older average -0.068%, new beats 100% of 200 draws

===== 2h, $10,00,000 a day =====
67 picked, 52 with the full 180 days
NEW, good volume      67 coins  3627 trades won 31.0% avg +0.047% of wallet t +1.73 | total +$1,739, per coin +$26, median +$10, 58% in profit | without best 2 trades +$1,140, best 3 coins +$499
NEW, thin            163 coins  8654 trades won 31.9% avg -0.033% of wallet t -1.50 | total -$2,681, per coin -$16, median -$14, 42% in profit | without best 2 trades -$3,066, best 3 coins -$3,537
OLDER, same volume    67 windows, 18 older coins to choose from: new +0.046%, older average -0.075%, new beats 100% of 200 draws

SMALLEST ORDER above the 7% margin cap on a $1,000 wallet: 20 entries, {'AKEUSD': 19, 'LABUSD': 1}

===== MAIN VERSION IN DETAIL =====
longs 2207 won 26% avg -0.024% total -$484, shorts 3039 won 35% avg +0.052% total +$1,693
year 2024: 2 coins 7 trades avg +0.834% total +$58
year 2025: 55 coins 2679 trades avg +0.059% total +$1,649
year 2026: 66 coins 2560 trades avg -0.023% total -$497
half 2026: 66 coins 2560 trades avg -0.023% total -$497
half before 2026: 55 coins 2686 trades avg +0.061% total +$1,706
kind crypto: 82 coins 4830 trades avg +0.029% total +$1,562
kind tokenised stock/commodity: 16 coins 416 trades avg -0.088% total -$353
without live ten      91 coins  4887 trades won 31.0% avg +0.003% of wallet t +0.08 | total +$249, per coin +$3, median -$1, 49% in profit | without best 2 trades -$350, best 3 coins -$902
live coins picked by the rule: ['AINUSD', 'AIOTUSD', 'BTWUSD', 'EVAAUSD', 'RIVERUSD', 'SKYAIUSD', 'ZECUSD']
TOP 10 (hindsight)
             trades  won  avg profit without_best_2
symbol   tf                                        
PIUSD    2h      36  53% +$13  +$475          +$309
ZECUSD   2h      53  42%  +$8  +$418          +$180
BIDUSD   2h      54  31%  +$6  +$348          +$191
PENGUUSD 2h      55  42%  +$6  +$329           +$80
AKEUSD   2h      43  21%  +$7  +$296          -$303
RIVERUSD 2h      45  38%  +$6  +$250          +$132
AVAAIUSD 2h      59  27%  +$4  +$217           +$85
LAYERUSD 2h      51  47%  +$4  +$196           +$97
TRUMPUSD 2h      50  36%  +$4  +$196           +$13
SOXLBUSD 2h      44  41%  +$4  +$196           +$92
WORST 5
            trades  won avg profit without_best_2
symbol  tf                                       
XMRUSD  2h      69  29% -$3  -$218          -$260
ZORAUSD 2h      71  24% -$3  -$218          -$281
DUSKUSD 2h      72  24% -$3  -$224          -$282
MONUSD  2h      78  23% -$3  -$258          -$310
FFUSD   2h      91  15% -$4  -$325          -$338
TOP 10 of 1h and 2h (hindsight)
             trades  won  avg profit without_best_2
symbol   tf                                        
PIUSD    1h      90  44%  +$5  +$482          +$277
         2h      36  53% +$13  +$475          +$309
ZECUSD   2h      53  42%  +$8  +$418          +$180
BIDUSD   2h      54  31%  +$6  +$348          +$191
PENGUUSD 2h      55  42%  +$6  +$329           +$80
AKEUSD   2h      43  21%  +$7  +$296          -$303
RIVERUSD 1h      97  38%  +$3  +$295          +$181
         2h      45  38%  +$6  +$250          +$132
ZECUSD   1h      96  36%  +$3  +$247           +$96
SOXLBUSD 1h      87  47%  +$3  +$246          +$137

===== ONE $1,000 WALLET, at most 10 new coins =====
1h all, 40 coins                  -$999 (-100%) worst fall 99.9% | 33 coins 3767 trades won 29.1% avg -0.133% t -2.92 | without best 2 -$1,138 | cut by volume 553, no margin 568
   longs 1700 won 25% avg -0.311% total -$732, shorts 2067 won 32% avg +0.013% total -$267
1h 2025, 40 coins                 -$919 (-92%) worst fall 92.8% | 20 coins 2268 trades won 29.9% avg -0.088% t -2.74 | without best 2 -$1,058 | cut by volume 494, no margin 0
1h 2026, 40 coins                 -$991 (-99%) worst fall 99.2% | 29 coins 1916 trades won 28.3% avg -0.227% t -3.53 | without best 2 -$1,109 | cut by volume 448, no margin 151
2h all, 40 coins                  -$625 (-63%) worst fall 88.6% | 40 coins 2174 trades won 29.5% avg +0.034% t +0.50 | without best 2 -$1,224 | cut by volume 460, no margin 1
   longs 911 won 25% avg +0.002% total -$574, shorts 1263 won 33% avg +0.058% total -$51
2h 2025, 40 coins                 -$229 (-23%) worst fall 63.3% | 20 coins 1116 trades won 30.0% avg +0.006% t +0.11 | without best 2 -$514 | cut by volume 263, no margin 0
2h 2026, 40 coins                 -$586 (-59%) worst fall 73.9% | 29 coins 1059 trades won 29.0% avg +0.003% t +0.04 | without best 2 -$1,184 | cut by volume 240, no margin 0

===== ADDED AFTER THE FIRST RUN: 2h, $1M =====
longs 1516 won 26% avg -0.015% total -$279, shorts 2111 won 35% avg +0.091% total +$2,018
2026                  45 coins  1807 trades won 30.3% avg +0.013% of wallet t +0.45 | total +$264, per coin +$6, median +$5, 53% in profit | without best 2 trades -$334, best 3 coins -$608
before 2026           38 coins  1820 trades won 31.7% avg +0.081% of wallet t +1.80 | total +$1,475, per coin +$39, median +$9, 61% in profit | without best 2 trades +$1,241, best 3 coins +$456
without live ten      60 coins  3268 trades won 31.0% avg +0.024% of wallet t +0.75 | total +$779, per coin +$13, median +$5, 55% in profit | without best 2 trades +$180, best 3 coins -$339
2h $1M all, 39 coins              -$477 (-48%) worst fall 85.3% | 39 coins 2071 trades won 28.9% avg +0.034% t +0.57 | without best 2 -$1,076 | cut by volume 394, no margin 0
2h $1M 2025, 39 coins             -$137 (-14%) worst fall 61.3% | 20 coins 1030 trades won 29.2% avg +0.019% t +0.30 | without best 2 -$328 | cut by volume 183, no margin 0
2h $1M 2026, 39 coins             -$409 (-41%) worst fall 70.0% | 29 coins 1041 trades won 28.6% avg +0.019% t +0.22 | without best 2 -$1,008 | cut by volume 242, no margin 0

===== INFO: LIVE TEN PLUS 3 NEW-COIN SLOTS (ten picked with hindsight) =====
slots: ['PIPPINUSD', 'MONUSD', 'XMRUSD', 'ALLOUSD', 'VELVETUSD', 'NBISBUSD']
live ten                          +$15,499 (+1550%) worst fall 16.1% | 10 coins 1162 trades won 32.7% avg +0.279% t +4.52 | without best 2 +$10,265 | cut by volume 425, no margin 0
+ 3 slots, same size              +$12,133 (+1213%) worst fall 27.3% | 16 coins 1538 trades won 31.7% avg +0.198% t +4.67 | without best 2 +$8,313 | cut by volume 599, no margin 0
+ 3 slots, all sizes x 10/13      +$6,972 (+697%) worst fall 24.0% | 16 coins 1538 trades won 31.7% avg +0.156% t +4.59 | without best 2 +$5,031 | cut by volume 465, no margin 0

MARKS [True, False, False, False, True, False]

RECENT: listed in the last 210 days, $500k a day or more over the last 15 days (not a recommendation)
  BTW        first trade 2026-10-01     $71,82,462 a day LIVE
  ANTB       first trade 2026-11-20     $54,11,876 a day (stock/commodity token)
  SILVER     first trade 2026-12-09     $43,28,115 a day (stock/commodity token)
  QQQB       first trade 2026-11-16     $34,69,519 a day (stock/commodity token)
  SNDKB      first trade 2026-07-09     $28,41,085 a day (stock/commodity token)
  NVDAB      first trade 2026-11-16     $24,68,093 a day (stock/commodity token)
  AKE        first trade 2026-07-22     $22,76,395 a day
  BR         first trade 2026-10-08     $15,00,205 a day
  SNXXB      first trade 2026-10-29     $11,75,048 a day (stock/commodity token)
  SOXLB      first trade 2026-07-09     $11,51,410 a day (stock/commodity token)
  MUB        first trade 2026-07-09     $11,46,416 a day (stock/commodity token)
  SPYB       first trade 2026-11-16      $7,20,576 a day (stock/commodity token)
  TSLAB      first trade 2026-11-16      $6,76,831 a day (stock/commodity token)
  AVGOB      first trade 2026-10-13      $6,52,105 a day (stock/commodity token)
  CAP        first trade 2026-10-08      $6,00,131 a day
  TQQQB      first trade 2026-10-29      $5,83,720 a day (stock/commodity token)
  MRNAB      first trade 2026-10-13      $5,75,872 a day (stock/commodity token)
  OIL        first trade 2026-09-30      $5,32,049 a day (stock/commodity token)
```
