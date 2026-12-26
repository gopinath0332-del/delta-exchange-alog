# Pausing entries after losses: not proven (26 December 2026)

Rules, data, controls and pass marks were fixed before the run; see `loss_pause_test.py`.
Only closed trades count as losses, and only new entries are blocked. Daily = 2% lost since 00:00 UTC,
drawdown = 15% under the peak, then 7 days without entries.

## Live ten, 25 December 2025 to 25 December 2026

| Pause | $3,800: return | Worst drop | Blocked entries | $1,000: return | Worst drop |
|---|---|---|---|---|---|
| None | +317% | 15.9% | 0 | +496% | 20.1% |
| Daily 2% | +295% | 15.4% | 37 | +541% | 18.8% |
| Drawdown 15% | +314% | 15.9% | 15 | +476% | 18.5% |
| Both | +281% | 15.3% | 62 | +505% | 16.8% |

At $3,800 every pause fails all four marks. The blocked trades averaged +0.12% to +0.19% of the wallet, about
as good as the others or better. The $1,000 wallet looks better (daily and both beat trading smaller), but it
was information only and beat 89-93% of the moved pauses, under the 95% mark.

## Random ten-coin portfolios, 100 a year

| Pause | 2025: none / paused / moved | 2026: none / paused / moved |
|---|---|---|
| Daily | -74.0% / -70.1% / -65.6% | -66.5% / -56.2% / -61.6% |
| Drawdown | -74.0% / -60.4% / -55.0% | -66.5% / -57.7% / -54.3% |
| Both | -74.0% / -63.3% / -51.6% | -66.5% / -52.1% / -53.2% |

Pausing loses less only because it trades less: the same pauses on random dates did better in four of six cases.

## Other settings (information)

Daily 1% to 5% and drawdown 10% to 20% with 3 to 14 days: +222% to +318%, worst drop 13.0% to 17.9%.
Stopping for good is far worse: +24% at a 15% drawdown, -3% at 10%.

Limits: the live ten were picked with hindsight; worst drop ignores open trades; a blocked trade is missed
completely, while the live bot might enter later in the same move; the test does not cover bot faults.
