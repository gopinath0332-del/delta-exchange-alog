# Trend-strength entry sizing for the Donchian strategy

Run on 2026-12-19. Research only; nothing live was changed.

## Verdict: Reject, for both A and B. Could be luck.

Sizing entries by trend strength did a little better than trading the same average size on every trade, but the gain is too small and too uneven to trust.

| Pass condition | A | B | Needed |
| :--- | ---: | ---: | ---: |
| t of d, 10 live coins | 1.33 | 1.01 | 2.24 |
| t of d, 167 held-out coins | 0.98 | 0.77 | 1.96 |
| Average d, first half / second half (bps of equity per week) | -2.8 / +90.2 | -51.1 / +142.5 | both above 0 |
| Return / max drawdown at 1x slippage (baseline 203.22) | 68.12 (cA 59.98) | 88.95 (cB 71.59) | beat both |
| Return / max drawdown at 2x slippage (baseline 128.56) | 47.29 (cA 40.25) | 63.48 (cB 49.62) | beat both |

Every condition fails for both variants. Average d is positive on both datasets, so by the rule set in advance this "could be luck".

What the numbers say:

- **The live-coin gain came only from the second half.** In the first half (to 2026-05-18) both variants did worse than a constant smaller size.
- **The lower drawdown comes from trading smaller.** A cut max drawdown from 18.52% to 9.83%, but the constant control cA cut it further, to 8.56%. The same holds for B (10.54%) and cB (10.02%).
- **The signal points the right way, weakly.** Entries with signal A above 0.5 averaged 2.29% per trade against 1.43% for entries at or below 0 (live coins). On held-out coins it was -0.10% against -0.35%. Even the weakest live-coin group made money, so shrinking those trades gave up profit.
- **Stretched entries did not do worse.** They averaged 2.17% against 1.60% for the rest on live coins, and -0.16% against -0.32% on held-out coins. By the definition fixed in advance (higher t), A does beat B on both datasets, which is why the logged output says "yes". That only matters if A passes, and it does not, so the stretch cut is not worth having. Outside the pre-set rule: B had the higher average d on both datasets.
- **The strategy itself loses on the held-out coins.** The baseline averaged -0.26% per trade over 24,237 trades (yearly Sharpe -1.94). The live coins' results should not be expected from other coins.

Two points on reading the pass mark:

- Return / max drawdown with compounding favours bigger size: the constant controls score far below the baseline although they take the same trades. "Beat the baseline" was therefore a very hard condition for any arm that only trades smaller. It does not change the verdict, because the other three conditions fail too.
- cA and cB have the same yearly Sharpe as the baseline by construction, since they are the same trades at a constant scale.

## Limits

- The 10 live coins and the strategy settings were already chosen on this same period, so the live-coin results are flattering for every arm.
- The history is short: 62 weeks, and SKYAI and AIOT only start in spring 2026.
- The coin list is today's, so coins that were delisted are missing.
- Funding is not included.
- Size is fixed at entry, not adjusted daily as in the paper, and the signal uses 1h/2h bars rather than daily bars.
- Fixed-stop exits are filled at the candle close, because the strategy never stores the reason that the fill mapping looks for. Losses are still capped at 5%, but some exits get a better price than the stop. This flatters every arm: with stop-price fills the baseline wallet ends at $27,964.81 instead of $38,640.88. The t values barely move (A 1.32, B 1.00), so the verdict is the same.
- The minimum of 2 contracts means a few small positions cannot shrink by the full multiplier.

## Status of the code

The optional `size_mult` in `backtest/portfolio_engine.py` and its unit test were **removed** after the Reject verdict. The script is kept for the record and stops with an error unless the patch below is applied again.

While the patch was in place, the default left the recorded baseline unchanged ($19,024.93 final wallet, 14.58% max drawdown, and the same figures at 0x to 4x slippage).

Unit tests (`venv/bin/python -m pytest tests/unit -v --no-cov`): 72 passed with the patch and its 7 tests, 65 passed after both were removed.

```diff
diff --git a/backtest/portfolio_engine.py b/backtest/portfolio_engine.py
index 28d2355..2e30ae7 100644
--- a/backtest/portfolio_engine.py
+++ b/backtest/portfolio_engine.py
@@ -72,6 +72,7 @@ class SharedWalletPortfolioEngine:
         Args:
             coin_trade_batches: List of dicts with keys:
                 symbol, timeframe, leverage, enable_partial_tp, stop_loss_pct, raw_trades
+                Each raw trade may carry an optional size_mult in (0, 1], default 1.0.
         """
         risk_pct = getattr(self.rm_config, "risk_pct_per_trade", 0.015)
         frac_cap = getattr(self.rm_config, "fractional_margin_cap", 0.07)
@@ -123,6 +124,7 @@ class SharedWalletPortfolioEngine:
                     "exit_price": exit_price,
                     "entry_atr": float(t.get("entry_atr", 0.0) or 0.0),
                     "exit_pct": float(t["exit_pct"]) if "exit_pct" in t else (0.5 if t["status"] == "PARTIAL" else 1.0),
+                    "size_mult": float(t.get("size_mult", 1.0)),
                 })
 
         trades_by_key: Dict[Any, List[Dict[str, Any]]] = {}
@@ -198,6 +200,14 @@ class SharedWalletPortfolioEngine:
                 else:
                     size = 2 if enable_ptp else 1
 
+                # Optional per-trade scaling (<= 1, so the caps above still hold)
+                mult = data["size_mult"]
+                if not 0.0 < mult <= 1.0:
+                    raise ValueError(f"size_mult must be in (0, 1], got {mult}")
+                if mult != 1.0:
+                    size = int(size * mult)
+                    size = max(2, size - size % 2) if enable_ptp else max(1, size)
+
                 actual_margin = (size * price * cv) / lev
                 if max_margin_usd is not None and actual_margin >= max_margin_usd * 0.99:
                     capped_entries += 1
```

## Choices fixed before any main-test number was seen (2026-12-19)

The brief left these open. They were written down before the first main run.

- **Rounding:** `int(size x m)`, then down to an even number, minimum 2 contracts.
- **Half split:** one date, the midpoint between the first signal-ready bar and the last bar. Wallet halves split by entry date, each starting at $1,000. Weekly d splits by week start.
- **Time buckets:** weeks run Monday to Sunday, days are UTC, both by the final exit of the trade. Yearly Sharpe uses 365 days.
- **"A beats B":** A has the higher t of d on both datasets.
- **Signal groups:** shown for signal A and signal B.
- **Held-out coins:** 2h files with at least 2,500 rows, minus all 10 live symbols. Tokenised stocks in that folder are included, as the rule says "every other coin". ORDERUSD is excluded because one row has a non-positive price, which would create fake fills.
- **Trades still open at the end of the data:** left out of the per-trade test, as they have no final exit.
- **Stop fills:** the existing flow fills fixed-stop exits at the candle close, not at the stop. The verdict uses that flow as requested. A run with stop-price fills is shown as a sensitivity and does not affect the verdict.

Note added after the run: no tokenised stock had 2,500 rows, so none is in the held-out set. PAXG, XAUT and SLVON (tokenised gold and silver) are.

## Full output

Commands: `venv/bin/python scratch/backtest_trend_strength_sizing.py` first, then once with `--heldout`.

Reproduction check: $19,024.93, max drawdown 14.58%

### Main test: 10 live coins

| Coin | Timeframe | Data from | Signal ready | Data to | Trades used |
| :--- | ---: | ---: | ---: | ---: | ---: |
| SKYAIUSD | 1h | 2026-05-04 | 2026-05-17 | 2026-12-18 | 133 |
| RIVERUSD | 1h | 2026-01-05 | 2026-01-18 | 2026-12-18 | 166 |
| BEATUSD | 1h | 2026-01-05 | 2026-01-18 | 2026-12-18 | 196 |
| HUSD | 2h | 2025-09-19 | 2025-10-15 | 2026-12-18 | 121 |
| EVAAUSD | 2h | 2025-10-07 | 2025-11-02 | 2026-12-18 | 135 |
| ZECUSD | 2h | 2025-10-06 | 2025-11-01 | 2026-12-18 | 107 |
| PIUSD | 2h | 2025-09-19 | 2025-10-15 | 2026-12-18 | 109 |
| WLDUSD | 2h | 2025-09-19 | 2025-10-15 | 2026-12-18 | 127 |
| KITEUSD | 2h | 2025-11-12 | 2025-12-08 | 2026-12-18 | 126 |
| AIOTUSD | 2h | 2026-04-14 | 2026-05-10 | 2026-12-18 | 54 |

#### Per-trade test, live coins

- Signal-ready period: 2025-10-15 to 2026-12-18, 10 coins, midpoint 2026-05-18
- Trades used: 1,272; dropped before the signal was ready: 59; still open at the end after a partial exit (left out): 2
- Constant multipliers: cA = 0.4538, cB = 0.5265

| Comparison | Weeks | Mean weekly d (bps of equity) | First half | Second half | t |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A vs cA | 62 | 42.177 | -2.805 | 90.158 | 1.33 |
| B vs cB | 62 | 42.591 | -51.057 | 142.482 | 1.01 |

| Arm | Yearly Sharpe | t |
| :--- | ---: | ---: |
| Baseline | 5.37 | 5.83 |
| A | 5.41 | 5.87 |
| cA | 5.37 | 5.83 |
| B | 5.09 | 5.52 |
| cB | 5.37 | 5.83 |

| Group | Trades | Average r | Std error |
| :--- | ---: | ---: | ---: |
| side x signal A <= 0 | 478 | 1.428% | 0.422% |
| side x signal A 0 to 0.5 | 336 | 1.712% | 0.548% |
| side x signal A > 0.5 | 458 | 2.294% | 0.479% |
| side x signal B <= 0 | 490 | 1.597% | 0.440% |
| side x signal B 0 to 0.5 | 221 | 1.487% | 0.610% |
| side x signal B > 0.5 | 561 | 2.134% | 0.430% |
| any side x z > 1.414 (stretched) | 480 | 2.168% | 0.488% |
| not stretched | 792 | 1.601% | 0.329% |
| all | 1,272 | 1.815% | 0.275% |

#### Shared wallet, $1,000 start

**Full period, 1x slippage**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $38,640.88 | 3,764.09% | 18.52% | 203.22 | 1.652 | 1274 | 0 |
| A | $7,697.92 | 669.79% | 9.83% | 68.12 | 1.761 | 1274 | 0 |
| cA | $6,136.72 | 513.67% | 8.56% | 59.98 | 1.680 | 1274 | 0 |
| B | $10,374.71 | 937.47% | 10.54% | 88.95 | 1.795 | 1274 | 0 |
| cB | $8,173.61 | 717.36% | 10.02% | 71.59 | 1.680 | 1274 | 0 |

**Full period, 2x slippage**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $26,849.29 | 2,584.93% | 20.11% | 128.56 | 1.544 | 1274 | 0 |
| A | $6,192.41 | 519.24% | 10.98% | 47.29 | 1.652 | 1274 | 0 |
| cA | $4,889.12 | 388.91% | 9.66% | 40.25 | 1.568 | 1274 | 0 |
| B | $8,432.02 | 743.20% | 11.71% | 63.48 | 1.695 | 1274 | 0 |
| cB | $6,580.28 | 558.03% | 11.25% | 49.62 | 1.585 | 1274 | 0 |

**Full period, 3x slippage**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $19,231.58 | 1,823.16% | 21.77% | 83.73 | 1.469 | 1274 | 0 |
| A | $5,169.87 | 416.99% | 12.04% | 34.65 | 1.558 | 1274 | 0 |
| cA | $3,993.68 | 299.37% | 10.69% | 28.01 | 1.475 | 1274 | 0 |
| B | $6,641.87 | 564.19% | 13.36% | 42.22 | 1.586 | 1274 | 0 |
| cB | $5,156.60 | 415.66% | 12.42% | 33.46 | 1.483 | 1274 | 0 |

**First half (entries before 2026-05-18), 1x slippage**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $3,061.37 | 206.14% | 18.52% | 11.13 | 1.468 | 483 | 0 |
| A | $1,624.88 | 62.49% | 9.83% | 6.36 | 1.396 | 483 | 0 |
| cA | $1,603.55 | 60.36% | 8.56% | 7.05 | 1.427 | 483 | 0 |
| B | $1,548.40 | 54.84% | 10.54% | 5.20 | 1.304 | 483 | 0 |
| cB | $1,784.91 | 78.49% | 10.02% | 7.83 | 1.449 | 483 | 0 |

**Second half (entries from 2026-05-18), 1x slippage**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $16,513.99 | 1,551.40% | 14.33% | 108.28 | 1.730 | 791 | 0 |
| A | $4,912.05 | 391.20% | 7.50% | 52.13 | 1.842 | 791 | 0 |
| cA | $3,875.81 | 287.58% | 6.40% | 44.91 | 1.728 | 791 | 0 |
| B | $6,694.76 | 569.48% | 8.54% | 66.72 | 1.884 | 791 | 0 |
| cB | $4,830.85 | 383.09% | 7.67% | 49.92 | 1.741 | 791 | 0 |

### Sensitivity, not part of the verdict: fixed stops filled at the stop price

#### Per-trade test, live coins, stop-price fills

- Signal-ready period: 2025-10-15 to 2026-12-18, 10 coins, midpoint 2026-05-18
- Trades used: 1,272; dropped before the signal was ready: 59; still open at the end after a partial exit (left out): 2
- Constant multipliers: cA = 0.4538, cB = 0.5265

| Comparison | Weeks | Mean weekly d (bps of equity) | First half | Second half | t |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A vs cA | 62 | 41.557 | -7.600 | 93.991 | 1.32 |
| B vs cB | 62 | 42.297 | -57.533 | 148.783 | 1.00 |

| Arm | Yearly Sharpe | t |
| :--- | ---: | ---: |
| Baseline | 4.78 | 5.19 |
| A | 4.88 | 5.30 |
| cA | 4.78 | 5.19 |
| B | 4.58 | 4.97 |
| cB | 4.78 | 5.19 |

| Group | Trades | Average r | Std error |
| :--- | ---: | ---: | ---: |
| side x signal A <= 0 | 478 | 0.831% | 0.395% |
| side x signal A 0 to 0.5 | 336 | 1.378% | 0.547% |
| side x signal A > 0.5 | 458 | 1.873% | 0.477% |
| side x signal B <= 0 | 490 | 1.014% | 0.417% |
| side x signal B 0 to 0.5 | 221 | 1.063% | 0.610% |
| side x signal B > 0.5 | 561 | 1.757% | 0.428% |
| any side x z > 1.414 (stretched) | 480 | 1.884% | 0.489% |
| not stretched | 792 | 1.027% | 0.315% |
| all | 1,272 | 1.351% | 0.269% |

**Full period, 1x slippage, stop-price fills**

| Arm | Final wallet | Return | Max DD | Return / max DD | Profit factor | Entries | Skipped |
| :--- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Baseline | $27,964.81 | 2,696.48% | 19.07% | 141.39 | 1.530 | 1273 | 0 |
| A | $6,293.57 | 529.36% | 10.13% | 52.27 | 1.641 | 1273 | 0 |
| cA | $4,849.39 | 384.94% | 9.08% | 42.37 | 1.553 | 1273 | 0 |
| B | $8,393.87 | 739.39% | 11.51% | 64.23 | 1.678 | 1273 | 0 |
| cB | $6,484.98 | 548.50% | 10.74% | 51.06 | 1.568 | 1273 | 0 |

### Held-out test

Coins: 1000BONK, 1000FLOKI, 1000PEPE, 1000SATS, 1000SHIB, 1MBABYDOGE, AAVE, ACT, ADA, AIGENSYN, AIN, AIO, AIXBT, ALT, API3, APT, ARB, ARC, ARIA, AR, ASTER, AUCTION, AVAAI, AVAX, AXS, BASED, BB, BCH, BERA, BILL, BIO, BLESS, BLUR, BMT, BNB, BTC, B, CAKE, CHIP, COAI, COOKIE, CROSS, DASH, DEEP, DOGE, DOGS, DOT, DUSK, DYDX, EDEN, EIGEN, ENA, ENJ, ETC, ETHFI, ETH, FARTCOIN, FF, FIL, FRAX, GALA, GIGGLE, GLM, GOAT, GRIFFAIN, HANA, HBAR, HIVE, HYPE, INIT, INJ, IOTA, IO, JASMY, JTO, JUP, KAITO, KSM, LAB, LAYER, LDO, LIGHT, LINK, LISTA, LIT, LTC, MANA, MANTA, MASK, MELANIA, MEME, ME, MMT, MON, MOODENG, MOVE, MUBARAK, M, NEAR, NEIRO, NOT, ONDO, OP, ORDI, PARTI, PAXG, PENDLE, PENGU, PEOPLE, PIEVERSE, PIPPIN, POL, POPCAT, PROVE, PUMP, RARE, RAVE, RED, RSR, RUNE, SAGA, SAHARA, SEI, SIGN, SIREN, SKL, SLVON, SOL, SOLV, SONIC, SOPH, SPX, STBL, STRK, STX, SUI, SUN, S, SUSHI, SWARMS, TAO, TIA, TNSR, TOWNS, TRB, TRUMP, TRX, TST, UNI, USUAL, VANA, VIRTUAL, VVV, WCT, WIF, WLFI, XAI, XAN, XAUT, XLM, XMR, XPL, XRP, ZEN, ZK, ZORA, ZRO

#### Per-trade test, held-out coins

- Signal-ready period: 2025-10-15 to 2026-12-18, 167 coins, midpoint 2026-05-18
- Trades used: 24,237; dropped before the signal was ready: 1,149; still open at the end after a partial exit (left out): 10
- Constant multipliers: cA = 0.4394, cB = 0.5129

| Comparison | Weeks | Mean weekly d (bps of equity) | First half | Second half | t |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A vs cA | 62 | 356.279 | 459.091 | 246.614 | 0.98 |
| B vs cB | 62 | 400.829 | 156.110 | 661.864 | 0.77 |

| Arm | Yearly Sharpe | t |
| :--- | ---: | ---: |
| Baseline | -1.94 | -2.11 |
| A | -1.33 | -1.45 |
| cA | -1.94 | -2.11 |
| B | -1.30 | -1.41 |
| cB | -1.94 | -2.11 |

| Group | Trades | Average r | Std error |
| :--- | ---: | ---: | ---: |
| side x signal A <= 0 | 9,292 | -0.353% | 0.068% |
| side x signal A 0 to 0.5 | 6,826 | -0.320% | 0.065% |
| side x signal A > 0.5 | 8,119 | -0.098% | 0.064% |
| side x signal B <= 0 | 9,456 | -0.357% | 0.067% |
| side x signal B 0 to 0.5 | 4,596 | -0.280% | 0.082% |
| side x signal B > 0.5 | 10,185 | -0.158% | 0.056% |
| any side x z > 1.414 (stretched) | 9,052 | -0.163% | 0.059% |
| not stretched | 15,185 | -0.315% | 0.050% |
| all | 24,237 | -0.258% | 0.038% |

#### Sensitivity: held-out coins, stop-price fills

- Signal-ready period: 2025-10-15 to 2026-12-18, 167 coins, midpoint 2026-05-18
- Trades used: 24,237; dropped before the signal was ready: 1,149; still open at the end after a partial exit (left out): 10
- Constant multipliers: cA = 0.4394, cB = 0.5129

| Comparison | Weeks | Mean weekly d (bps of equity) | First half | Second half | t |
| :--- | ---: | ---: | ---: | ---: | ---: |
| A vs cA | 62 | 353.790 | 445.963 | 255.473 | 0.97 |
| B vs cB | 62 | 399.704 | 140.985 | 675.671 | 0.77 |

| Arm | Yearly Sharpe | t |
| :--- | ---: | ---: |
| Baseline | -2.36 | -2.56 |
| A | -1.69 | -1.84 |
| cA | -2.36 | -2.56 |
| B | -1.64 | -1.78 |
| cB | -2.36 | -2.56 |

| Group | Trades | Average r | Std error |
| :--- | ---: | ---: | ---: |
| side x signal A <= 0 | 9,292 | -0.478% | 0.067% |
| side x signal A 0 to 0.5 | 6,826 | -0.416% | 0.065% |
| side x signal A > 0.5 | 8,119 | -0.226% | 0.064% |
| side x signal B <= 0 | 9,456 | -0.479% | 0.067% |
| side x signal B 0 to 0.5 | 4,596 | -0.395% | 0.082% |
| side x signal B > 0.5 | 10,185 | -0.272% | 0.056% |
| any side x z > 1.414 (stretched) | 9,052 | -0.279% | 0.059% |
| not stretched | 15,185 | -0.434% | 0.050% |
| all | 24,237 | -0.376% | 0.038% |

### Pass mark

| Variant | Condition | Value | Met |
| :--- | ---: | ---: | ---: |
| A | t of d, live coins, at least 2.24 | 1.33 | **no** |
| A | t of d, held-out, at least 1.96 | 0.98 | **no** |
| A | Mean d positive in both halves | -2.805 / 90.158 bps | **no** |
| A | Return / max DD beats baseline and cA, 1x slippage | 68.12 vs 203.22 and 59.98 | **no** |
| A | Return / max DD beats baseline and cA, 2x slippage | 47.29 vs 128.56 and 40.25 | **no** |
| A | **Overall** |  | **REJECT** |
| B | t of d, live coins, at least 2.24 | 1.01 | **no** |
| B | t of d, held-out, at least 1.96 | 0.77 | **no** |
| B | Mean d positive in both halves | -51.057 / 142.482 bps | **no** |
| B | Return / max DD beats baseline and cB, 1x slippage | 88.95 vs 203.22 and 71.59 | **no** |
| B | Return / max DD beats baseline and cB, 2x slippage | 63.48 vs 128.56 and 49.62 | **no** |
| B | **Overall** |  | **REJECT** |

Stretch cut worth having (A has a higher t than B on both datasets): yes
