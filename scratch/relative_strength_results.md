# Cross-coin strategies on all crypto perpetuals (2026-12-25)

**Verdict: none of three rules is proven. Nothing goes live. Momentum, the only lead, was then rejected on Binance history (last section).**

- Data: daily candles and funding from Delta, 28 May 2024 to 18 December 2026, 226 crypto coins including
  delisted ones. No stock, fund or metal tokens.
- Each week, from the 40 most traded coins: buy 20%, short 20%, $0.50 on each side per $1 of capital.
- Costs: 0.15% per side plus actual funding. Rules and pass marks are in `relative_strength_test.py`.
- "Unseen" = before 18 December 2025, never used by an earlier test. "Reused" = the year after it.

## All coins (the evidence)

| Rule | Net a year, unseen | Net a year, reused | Whole span | Weekly t (needs 2.4) | Worst drop | Verdict |
| :--- | ---: | ---: | ---: | ---: | ---: | :--- |
| Momentum: long strongest, short weakest (28 days) | +16.9% | +68.0% | +36.9% | 1.77 | 36% | Fail |
| Carry: long lowest funding, short highest (7 days) | +25.3% | +7.6% | +18.4% | 0.97 | 48% | Fail |
| Calm: long least volatile, short most volatile | +60.0% | -70.8% | +8.8% | 0.27 | 81% | Fail |

## Without the live Donchian coins (what could run beside Donchian today)

| Rule | Net a year, unseen | Net a year, reused | Whole span | Weekly t | Worst drop |
| :--- | ---: | ---: | ---: | ---: | ---: |
| Momentum | +15.6% | +10.4% | +13.6% | 0.72 | 36% |
| Carry | +24.6% | +18.0% | +22.0% | 1.49 | 29% |
| Calm | +61.2% | -46.6% | +19.0% | 0.68 | 56% |

Percent of capital a year, no compounding.

## Notes
- Only momentum was fixed before any result. Carry and calm were added after it failed, so "unseen" is
  weaker evidence for them.
- The first run left out the live coins. That is a hindsight filter (they were picked in late 2026 for how
  they moved that year), so all coins is the fair test. This was corrected after seeing momentum's result.
- Momentum fails only mark 2. Most of its profit is in the reused year; on unseen data alone t is 0.75.
  Lookbacks of 7 and 14 days are weak, 28 and 56 days are positive over the whole span.
- Carry fails marks 1 and 4 as written because those leave out funding, its income. With funding counted it
  meets them, but still fails mark 2, and a 1- or 3-day hold loses in the reused year. Worst day -25.8%.
- The "beats random" mark is too easy: random picks change every week and so spread their risk more.
- Not modelled: stops, integer contract sizes, price impact.

# Momentum on Binance, January 2020 to May 2024 (2026-12-26)

**Verdict: rejected.** The rule was run unchanged; the plan in `momentum_binance_test.py` was written
before the prices were downloaded. 294 coins, 36 of them no longer trading on the last day. No day overlaps the Delta test.
The first run missed nine delisted or relisted coins that the API returned nothing for (t 1.17). They were
added from the archive and the same rule rerun; figures below are the complete run. LITUSDT has a 5-day gap.

| | First half (to 19 Apr 2022) | Second half | Whole span |
| :--- | ---: | ---: | ---: |
| Net a year | +38.8% | -2.4% | +18.2% |
| Weekly t (needs 2.4) | 1.41 | -0.15 | 1.15 |
| Alpha a year | +45.4% | -2.2% | +21.3% |

- Fails mark 2 (t) and mark 3 (alpha positive in both halves); passes the other three. Worst drop 36%.
- By year: 2020 +39.7%, 2021 +51.3%, 2022 -7.8%, 2023 -3.3%, 2024 to May -3.1%.
- No look-back or hold in the information table reaches t 2.4 either (best 1.82).
- Both tests joined (March 2020 to December 2026): +25.3% a year, t 2.01, worst drop 46%. Still under 2.4,
  and almost flat from 2022 to mid-December 2025 (+3.0% a year, t 0.24). Computed after the verdict.
