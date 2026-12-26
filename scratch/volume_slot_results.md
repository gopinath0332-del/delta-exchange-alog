# An 11th slot on the highest-volume coin: rejected (26 December 2026)

Rules, controls and pass marks were fixed before the run; see `volume_slot_test.py`.
Delta, 1 July 2024 to 25 December 2026, all coins with delisted ones, live costs, $3,800 wallet.
Three checks were added after the results: the live ten allowed as picks, the ten alone at 10/11 risk, unit tests.

## What gets picked
Highest dollar volume is BTC or ETH 98.5% (8h), 99.0% (12h) and 99.7% (24h) of the time, so the window hardly matters.
Without those two it is mostly SOL and gold. "surge" (window volume against the coin's own 30-day normal, among the 60
most traded) really changes coins: 136 to 170 different ones.

## The slot alone (average trade in % of wallet after costs)

| Version | Window | 1h: trade | 1h: 2.5 years | 1h: beats random | 2h: trade | 2h: 2.5 years | 2h: beats random |
|---|---|---|---|---|---|---|---|
| Highest volume | 8h | -0.131 | -44% | 1% | -0.107 | -22% | 9% |
| Highest volume | 12h | -0.133 | -44% | 1% | -0.105 | -23% | 10% |
| Highest volume | 24h | -0.138 | -46% | 1% | -0.103 | -22% | 11% |
| Surge | 8h | -0.047 | -29% | 42% | -0.032 | -16% | 37% |
| Surge | 12h | -0.103 | -44% | 6% | -0.079 | -28% | 21% |
| Surge | 24h | -0.120 | -46% | 2% | -0.125 | -34% | 4% |

All 12 fail all six marks. "Beats random": share of 300 slots picking a random coin of the same 60 that did worse; those
lose too (median -0.04 on 1h, -0.01 to -0.02 on 2h).

## With the live ten, 25 December 2025 to 25 December 2026 (information; the ten were picked with hindsight)
Ten alone +317%, worst drop 15.9%. Ten + slot at the same total bet: highest volume +213% to +248%, drop 15.7% to 18.0%;
surge +242% to +315%, drop 13.3% to 18.4%. No version earned more than the ten alone.
Closest was surge 1h/8h: +315% with a drop of 13.3%, so nearly the same return with a smaller drop. (The ten alone at
10/11 risk: +291%, 15.0%.) It does not change the verdict: it is one of 12 versions over one year, the same slot alone
lost 29% over the full period with a losing first half, and the 12h and 24h windows were clearly worse.

## Other versions (information)
- Staying with the pick until it has traded: 11 of 12 lose. Surge 2h/24h makes +0.075 a trade (+17% in 2.5 years), but
  t is 0.65, 8h and 12h lose, and it loses without its three best coins.
- Without BTC and ETH: 10 of 12 lose, best t 0.30.
- Live ten allowed as picks (surge): 10 of 12 lose, best t 0.60.

## Volume change: last window against the window just before it (added the same day)
What the user meant, with 12h. Added after the first run; same rules, controls and marks, fixed before its result.
Ranked among the 60 most traded coins.

| Window | 1h: trade | 1h: 2.5 years | 1h: beats random | 2h: trade | 2h: 2.5 years | 2h: beats random |
|---|---|---|---|---|---|---|
| 8h | -0.077 | -48% | 12% | -0.014 | -8% | 47% |
| **12h** | -0.049 | -34% | 45% | 0.000 | -2% | 59% |
| 24h | -0.092 | -44% | 11% | -0.082 | -27% | 21% |

All fail. 12h on 2h breaks even (t 0.00): +0.166 a trade before October 2025, -0.120 after, worst drop 38%.
With the live ten: 12h gives +251% (drop 20.9%) on 1h and +237% (17.9%) on 2h, against +317% (15.9%) for the ten alone.
Staying with the pick until it has traded: all six lose (12h: -29% on 1h, -26% on 2h).
At 12h the 5% volume cap shrank 61% (1h) and 48% (2h) of the trade legs.

Limits: worst drop is on closed trades; per-trade averages ignore whole-contract rounding (the wallet returns include it).
