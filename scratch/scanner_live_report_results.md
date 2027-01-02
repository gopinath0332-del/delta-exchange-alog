# Backtest of the rebuilt scanner, 2 January 2027

Plan and pass marks in `scanner_live_report.py`, fixed before the run. Full report: `reports/scanner/report.html` (not in git; run the script).
Evidence only; the user decides. Example wallet $10,000, 2h, 180 days per coin, to 25 December 2026.

| Mark | Number | Met |
| :--- | :--- | :--- |
| Average trade above zero | +0.005% of wallet, 107 coins, 6,064 trades, 30.4% won | yes |
| t at least 3.8 | 0.39 | no |
| Profit in both halves | +$8,994 before 2026, -$5,572 in 2026 | no |
| Profit without the best 3 coins | -$4,087 | no |
| Beats 95% of random new listings | 100% of 200 draws (+0.008% against -0.022%) | yes |
| One shared wallet makes money | -$4,119 (-41%), worst fall 58.2% | no |

- Live ten on $10,000, same year they were picked on: +388%, worst fall 12.6%. With 3 scanner slots: +346%, 16.3%.
- Thin-volume warning: across all coins thin trades did no worse (-0.010% against -0.018%); the live ten made less while thin
  (+0.094% against +0.154%). The backtest shrinks orders in thin coins, the live bot does not.
- Open interest is not tested (no old data). About 655 variants tried in total.
- The first two runs were invalid: `tf_job` changes the timeframe its worker process loads. It now runs last; two runs are
  identical and a separate clean check agrees on all 107 coins. `new_listings_test.py` was not affected (it runs `tf_job` last).
