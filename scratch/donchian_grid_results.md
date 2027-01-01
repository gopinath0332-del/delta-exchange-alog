# Donchian band combinations: 144 tried (1 January 2027)

Grid, data and marks were fixed before the run; see `donchian_grid_test.py`. Example wallet $1,000, after costs.
Written long entry/exit | short entry/exit. Live is 20/9 | 9/20. Everything except the bands is live.

## Marks for the winner on the live ten, 9/9 | 9/20 (found with hindsight)

| Mark | Result |
|---|---|
| 1. Beats live in both halves | missed: +262% against +172%, then +149% against +159% |
| 2. The pick of one half beats live in the other, both ways | missed: +133% against +159%, and +53% against +172% |
| 3. The pick of one random year beats live in the other, both ways | met, as a smaller loss: -52% against -66%, and -34% against -74% |
| 4. Makes money on random coins in 2025 and 2026 | missed: -83% and -73% |
| 5. t of the monthly difference to live at least 3.8 | missed: 0.49 |

- Combinations that did well in one half did not do well in the other (rank correlation -0.14).
- Combinations that did best on the live ten did worst on random coins (rank correlation -0.66 with 2026).
- On random coins no combination made an average profit in either year. Slow entries (55) lost least. In 2026 that was
  almost only fewer trades: average trade -0.069% for long entry 55, -0.070% for live.
- Limits as in `donchian_bands_results.md`. About 642 variants tried. The decision is the user's.

## Full output (year, h1, h2, r2025, r2026 are returns in %; avg is % of wallet per trade)

```

TOP 10 on the live ten (hindsight)
              rank     year  year_fall  trades     won    avg      t     longs    shorts     best2       h1  h1_fall       h2  h2_fall   r2025   r2026  r2025_avg  r2026_avg
combo
9/9 | 9/20       1  602.601     20.828    1368  34.503  0.160  4.498  1723.905  4302.103  5193.565  261.568   20.828  149.320   20.359 -82.793 -73.373     -0.082     -0.080
9/20 | 9/20      2  588.040     21.167    1349  34.248  0.161  4.402  1752.497  4127.899  5076.701  272.234   21.167  132.937   20.261 -83.500 -70.851     -0.085     -0.077
9/5 | 9/20       3  584.066     21.863    1420  34.718  0.153  3.953  1879.335  3961.327  5018.261  248.444   21.863  143.235   17.748 -84.065 -71.346     -0.083     -0.074
9/20 | 9/9       4  559.508     21.277    1393  34.027  0.152  4.135  1755.703  3839.381  4810.833  270.300   21.277  112.603   25.082 -82.824 -71.698     -0.082     -0.077
9/9 | 9/9        5  558.909     21.180    1412  34.278  0.149  4.273  1633.549  3955.542  4795.907  251.358   21.180  125.078   25.554 -82.062 -74.112     -0.079     -0.080
9/5 | 9/9        6  550.836     22.194    1463  34.518  0.144  3.947  1828.426  3679.930  4704.099  240.043   22.194  121.459   22.945 -83.402 -71.723     -0.082     -0.072
9/20 | 20/20     7  502.061     18.213    1213  34.542  0.166  3.839  1509.210  3511.396  4262.750  242.082   18.213  105.052   22.132 -71.811 -67.946     -0.069     -0.080
20/5 | 9/20      8  501.290     20.033    1294  34.544  0.158  3.455  1563.851  3449.049  4253.841  184.380   20.033  149.948   18.861 -77.234 -63.556     -0.070     -0.063
20/20 | 9/20     9  499.656     20.337    1247  34.483  0.163  3.710  1664.131  3332.426  4246.130  178.616   20.337  146.734   17.843 -74.985 -65.697     -0.068     -0.070
20/9 | 9/20     10  496.239     20.139    1261  34.576  0.161  3.497  1487.696  3474.698  4204.271  171.656   20.139  159.106   16.929 -73.968 -66.458     -0.065     -0.070

LIVE, MIRROR, 20/20
               rank     year  year_fall  trades     won    avg      t     longs    shorts     best2       h1  h1_fall       h2  h2_fall   r2025   r2026  r2025_avg  r2026_avg
combo
20/9 | 9/20      10  496.239     20.139    1261  34.576  0.161  3.497  1487.696  3474.698  4204.271  171.656   20.139  159.106   16.929 -73.968 -66.458     -0.065     -0.070
20/9 | 20/9      32  378.025     20.520    1137  34.828  0.156  2.711  1273.123  2507.127  3087.725  155.408   15.480  102.726   26.565 -56.753 -62.372     -0.043     -0.072
20/20 | 20/20    19  444.294     16.635    1094  35.009  0.175  3.074  1500.932  2942.012  3720.630  170.586   16.299  122.893   21.700 -60.050 -61.403     -0.050     -0.073

BOTTOM 3
             rank     year  year_fall  trades     won    avg      t    longs   shorts    best2      h1  h1_fall      h2  h2_fall   r2025   r2026  r2025_avg  r2026_avg
combo
30/5 | 55/5   142  111.949     29.881     923  32.611  0.100  1.390  453.719  665.766  805.561  58.321   20.222  35.434   33.055 -43.999 -56.854     -0.034     -0.083
55/5 | 55/5   143  111.431     27.402     801  32.959  0.112  1.524  494.460  619.846  821.964  27.627   27.402  62.874   22.486 -23.377 -49.281     -0.009     -0.077
55/9 | 55/5   144  109.684     21.518     790  33.038  0.112  1.526  503.554  593.282  805.292  26.983   21.518  63.434   22.447 -22.913 -52.351     -0.007     -0.086

SPREAD
        year     h1     h2  r2025  r2026
count  144.0  144.0  144.0  144.0  144.0
mean   290.2  128.0   87.3  -56.4  -62.0
std    119.2   69.7   41.5   16.6    6.8
min    109.7   27.0   15.6  -84.1  -77.1
25%    209.2   61.7   53.9  -70.5  -67.8
50%    275.9  114.1   83.4  -58.8  -62.0
75%    365.7  184.0  120.2  -47.3  -57.2
max    602.6  272.2  196.7  -22.9  -48.3
rank correlation: halves -0.14 | random years 0.85 | live ten and random 2026 -0.66

AVERAGE by long entry
          year       h1       h2   r2025   r2026  r2025_avg  r2026_avg
combo
9      394.487  220.570   72.693 -73.544 -70.800     -0.072     -0.087
20     344.769  157.809   88.049 -62.138 -63.254     -0.054     -0.078
30     213.484   87.188   77.894 -53.361 -60.434     -0.040     -0.076
55     208.093   46.520  110.628 -36.706 -53.708     -0.019     -0.069

AVERAGE by long exit
          year       h1      h2   r2025   r2026  r2025_avg  r2026_avg
combo
5      289.148  125.019  87.399 -57.008 -60.449     -0.046     -0.073
9      287.911  123.878  91.856 -55.410 -63.332     -0.045     -0.080
20     293.566  135.170  82.693 -56.893 -62.366     -0.048     -0.080

AVERAGE by short entry
          year       h1       h2   r2025   r2026  r2025_avg  r2026_avg
combo
9      384.044  136.733  134.038 -71.925 -65.522     -0.061     -0.067
20     327.188  126.441  108.487 -52.690 -60.864     -0.039     -0.071
30     266.268  136.490   65.815 -49.619 -62.026     -0.037     -0.081
55     183.332  112.424   40.925 -51.515 -59.785     -0.049     -0.091

AVERAGE by short exit
          year       h1       h2   r2025   r2026  r2025_avg  r2026_avg
combo
5      241.737  109.544   79.138 -54.937 -63.842     -0.042     -0.079
9      301.359  135.501   82.726 -56.706 -61.381     -0.047     -0.077
20     327.529  139.021  100.085 -57.669 -60.925     -0.049     -0.077
chosen on h1: 9/20 | 9/20 (+272%, live +172%) -> h2 +133%, live +159%, place 22 of 144; top 10 of h1 average +100%, all +87%
chosen on h2: 55/5 | 9/20 (+197%, live +159%) -> h1 +53%, live +172%, place 119 of 144; top 10 of h2 average +78%, all +128%
chosen on r2025: 55/9 | 55/5 (-23%, live -74%) -> r2026 -52%, live -66%, place 15 of 144; top 10 of r2025 average -53%, all -62%
chosen on r2026: 55/5 | 55/20 (-48%, live -66%) -> r2025 -34%, live -74%, place 26 of 144; top 10 of r2026 average -30%, all -56%

WINNER 9/9 | 9/20: monthly difference to live {'2025-12': -1.6, '2026-01': 6.3, '2026-02': 11.4, '2026-03': 4.1, '2026-04': 18.3, '2026-05': 5.4, '2026-06': -14.7, '2026-07': -5.1, '2026-08': -4.6, '2026-09': -3.3, '2026-10': 5.4, '2026-11': -3.2, '2026-12': -3.4} t 0.49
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
best on random coins, both years:
             rank     year  year_fall  trades     won    avg      t   longs   shorts    best2      h1  h1_fall      h2  h2_fall   r2025   r2026  r2025_avg  r2026_avg
combo
55/5 | 55/5   143  111.431     27.402     801  32.959  0.112  1.524  494.46  619.846  821.964  27.627   27.402  62.874   22.486 -23.377 -49.281     -0.009     -0.077
random: combinations with an average profit 0 in 2025, 0 in 2026
MARKS [False, False, True, False, False]
```
