Still reading. The live order path and the runner are done, and I've found a few real problems. Next I'm checking the order retry logic, persistence, the backtest engines and the tests.

I've finished reading and the unit tests pass (36 of 36). Here is the report.

**What this repo does:** A Python bot that trades crypto futures with real money on Delta Exchange India. It runs a Donchian channel strategy on 10 coins, places market orders with an exchange stop-loss, and records trades in Firestore. It also has backtest engines for testing the strategy on past data.
**Load I assumed:** one process on a Raspberry Pi, with 10 coin threads sharing one exchange account and one API client. Request volume is low; a wrong order costs real money.

## Must fix

1. **[FIXED] The "retry failed exit" never sends the close order** (`core/runner.py:623-686`, `core/trading.py:668`, `core/trading.py:716`)
   - **What this is:** If an exit order fails (say an API timeout), the runner saves `pending_exit_action` and should retry the close on the next 10-minute cycle.
   - **Problem:** The retry goes through `execute_strategy_signal(..., is_reconciliation=True)`, and that flag skips order placement. So nothing is sold. The code still writes a `[SYNC]` exit to Firestore and clears the flag. The position stays open on the exchange, but the trade journal shows it closed.
   - **Fix:** Pass `is_reconciliation=False` when the action came from `pending_exit_action`. One local bool, one argument.
   - **If we skip it:** After a timed-out exit, the position stays open until the signal fires again (up to one candle later), and the journal holds a fake exit.
   - **Fixed differently than proposed:** only flipping the flag would close the position but leave the strategy thinking it is still LONG, so the next cycle would journal a second "External Exit". Instead the retry goes through the normal signal path: a real order (no `is_reconciliation`), `update_position_state` on success, and `pending_exit_action` stored again on failure, so the close is retried every cycle while the exchange position stays open. A pending full exit also wins over a partial or milestone exit fired in the same cycle. Test: `tests/unit/test_runner_exit_retry.py`.

2. **[FIXED] A timed-out entry order counts as "filled" even when it never landed** (`api/rest_client.py:1008-1009`)
   - **What this is:** After a timeout, `place_order` checks the position before retrying, so it doesn't send the same order twice.
   - **Problem:** The rule `buy filled if size >= 0` only works for closing a short. For a new long from flat, size 0 passes as "filled". The call returns a fake success, the strategy marks itself LONG, and there is no position. The same goes for a sell entry.
   - **Fix:** Read the position size once before the first attempt. Count the order as filled only if the size moved in the order's direction (`(now - before) * (+1 if buy else -1) > 0`).
   - **If we skip it:** Missed entries are reported as done, and next cycle the bot journals a made-up exit.
   - **Fix (done):** `place_order` reads the position size once before the first attempt (new `_position_size` helper) and, after a timeout, counts the order as filled only if the size moved in the order's direction. If the size cannot be read (before the order or after the timeout), it no longer retries blindly: it raises, because a retry it cannot verify could double the order. This costs one extra `get_positions` call per real order. Test: `tests/unit/test_place_order_timeout.py`.

3. **[FIXED] Early returns look like success to the runner** (`core/trading.py:438-440`, `core/trading.py:645-666`; read at `core/runner.py:796-817`)
   - **What this is:** `execute_strategy_signal` returns `None` on its guard paths: product not found, duplicate entry, and "could not check positions".
   - **Problem:** The runner treats only `success is False` as failure, so `None` counts as success. If `get_positions` fails during an entry, no order is placed, but the strategy still updates itself to LONG/SHORT.
   - **Fix:** Make those `return` lines `return {"success": False, "error": "..."}`.
   - **If we skip it:** One API error makes the bot believe it is in a trade it never opened.
   - **Fix (done):** All five bare returns now return `{"success": False, "error": ...}`: product not found, unknown action, duplicate entry (paper and live), and position check failed. The runner then skips the state update. A failed exit on these paths is stored as `pending_exit_action` and retried next cycle while the position is open. Tests: `test_entry_reports_failure_when_position_check_fails` and `test_entry_reports_failure_when_product_missing` in `tests/unit/test_reconciliation_pnl.py`.

4. **[FIXED] Live partial take-profit checks the Heikin Ashi close, not the live price** (`strategies/donchian_strategy.py:228`, `:295-299`)
   - **What this is:** The guide says the 50% partial exit fires when the live price touches entry ± 6×ATR. (Heikin Ashi, or HA, is a smoothed candle: its close is the average of open, high, low and close.)
   - **Problem:** `current_price = df['close'].iloc[-1]` reads the HA close of the candle still forming. A spike that touches the target can still leave the HA close below it, so no partial exit fires.
   - **Correction:** The audit also said the backtest overstates results because it triggers on the HA high. That was wrong: the HA high only rises above the raw high after a drop, so for a long 6×ATR in profit both triggers fired on the same bars (194 partial exits either way). The backtest was right; only live was off.
   - **Fix (done):** Live uses `raw_close` of the forming candle. `apply_heikin_ashi` keeps `raw_high`/`raw_low`, and the backtest partial trigger uses them, so live and backtest use the same rule. Test: `tests/unit/test_donchian_partial_tp.py`.
   - **Backtest check** (10 live coins, `../backtest-data/crypto-futures-snapshot-2026-12-11`, last year: 2h from 12 Jan 2026, 1h from 27 Jun 2026, to 11 Dec 2026; shared $1,000 wallet):

     | | Backtest before = after fix | Old live rule (simulated) |
     |---|---|---|
     | Final wallet | $19,024.93 | $12,351.33 |
     | Return | +1,802.49% | +1,135.13% |
     | Max drawdown | 14.58% | 15.21% |
     | Profit factor | 1.66 | 1.55 |
     | Partial exits | 194 | 160 |

     The old live rule is simulated with the HA close at bar end, so it understates how often the old code fired; the real gap is smaller than shown. Live checks every 10 minutes, so the backtest is a slightly generous upper bound for the fixed live bot.

## Should fix

5. **[FIXED] A failed stop-loss leaves the position without an exchange stop** (`core/trading.py:823-826`)
   - **What this is:** After each entry, the bot places a bracket stop at a 25% margin loss.
   - **Problem:** If that request fails, it only sends an alert. A 5x position then has no exchange stop until the strategy checks at the next candle close, 1–2 hours later.
   - **Fix:** Retry once. If it fails again, close the position with a market order.
   - **If we skip it:** One API error plus a sharp move can lose far more than 25% of margin.
   - **Fix (done):** The bracket is retried once after 2 s. If it fails again, the entry size is closed with a `reduce_only="true"` market order (so it can never open a reverse position) and a "position closed" alert is sent. The entry is still journalled; the next cycle's reconciliation sees the exchange flat and journals the exit with real PnL. If the close also fails, an `URGENT` alert asks for a manual close. Tests: `tests/unit/test_stop_loss_fallback.py`. Guide updated (exit rule 4).

6. **[FIXED] When equity is missing, sizing falls back to 2 contracts** (`core/trading.py:198`, `:231-233`, `:509-512`)
   - **What this is:** Fractional sizing needs the wallet equity.
   - **Problem:** If the wallet call fails or "USD" is missing, `equity` is `None`. Then `equity * fractional_margin_cap` raises an error, the catch returns 2 contracts, and the trade goes ahead at a size nobody chose.
   - **Fix:** In fractional mode with no equity, skip the entry and return failure.
   - **If we skip it:** Sizes become silently wrong whenever the wallet API has trouble.
   - **Fix (done):** In the live caller (`execute_strategy_signal`), a missing settlement balance, a failed wallet call, or an `ERROR` result from `calculate_position_size` now skips the entry: no order, no journal, `{"success": False}` to the runner, and an "Entry Skipped" Discord alert. `calculate_position_size` itself keeps its fallback because the backtests call it and never pass a missing equity. Tests: `tests/unit/test_entry_sizing_guard.py`. Guide updated (sizing Step 1).

7. **The risky live logic has no tests** (`tests/unit/`)
   - **What this is:** The unit tests cover sizing, fees, reconciliation PnL, MAE/MFE (worst and best price reached during a trade) and error formatting.
   - **Problem:** Nothing tests the `place_order` timeout check, the exit retry, the guard returns or Donchian `check_signals`. Each of findings 1–4 would have failed a simple test.
   - **Fix:** One offline test per finding, using a fake client and a synthetic DataFrame.
   - **If we skip it:** The same mistakes come back after the next change.

8. **[FIXED] Wallet-balance parsing is copied 4 times** (`core/trading.py:844-885`, `core/runner.py:224-282`, `:1229-1252`, `:1335-1371`)
   - **What this is:** Four blocks that find the USD balance in the wallet response.
   - **Problem:** They already disagree: one reads `balance`, the others `available_balance`, and one falls back to the first asset whatever it is.
   - **Fix:** Keep one `find_balance(wallet_data, asset)` helper and call it from all four places. About -80 lines.
   - **If we skip it:** A change to the API response shape has to be fixed in four places.
   - **Fix (done):** One `find_balance(wallet_data, asset)` in `core/trading.py` now serves all five copies (the four above plus the sizing lookup in `execute_strategy_signal`, which only handled `{"result": [...]}`). The three startup messages in `core/runner.py` share `_wallet_balance_str()`: USD, else USDT, else the first asset. Each caller keeps its field on purpose: sizing reads total `balance` (equity); trade alerts and the startup message read `available_balance`. Also fixes the single-coin startup message, where a found USDT balance was overwritten by the first asset. Net -104 lines. Test: `tests/unit/test_wallet_balance.py`.

## Nice to have

9. **Stripping "USD" before "USDT" breaks USDT symbol names** (`core/trading.py:266`, `:325`)
   - **What this is:** These lines turn a symbol into its base asset, to look up config and contract size.
   - **Problem:** `"BTCUSDT"` becomes `"BTCT"`. Also, `PIUSD` becomes `PI`, so the `single_coin.PIU` key never matches. Today's live coins are all USD, and multi-coin settings override this, so nothing breaks yet.
   - **Fix:** Strip "USDT" first. Rename the `PIU` key to `PI` (or delete it).

10. **[FIXED] Every signal downloads the whole product list** (`core/trading.py:435`)
    - **What this is:** `execute_strategy_signal` calls `get_products()` to find the product id and tick size.
    - **Problem:** The runner already fetched and cached this product at startup. This costs one extra call against the 150-requests-per-5-minutes limit on every signal.
    - **Fix (done):** `execute_strategy_signal` takes an optional `product=`; both runner calls (signal and reconciliation) pass the startup-cached `target_prod_init`. If the startup fetch failed (`None`), it still falls back to `get_products()`. Test: `test_execute_strategy_signal_uses_cached_product_without_fetching` in `tests/unit/test_reconciliation_pnl.py`.

11. **Two one-off comparison scripts sit in the repo root** (`run_milestone_comparison.py`, 1,136 lines; `run_sl_comparison.py`, 792 lines)
    - **What this is:** Research scripts. Nothing in the repo references them, and milestones are now turned off.
    - **Fix:** Move them to `scratch/` (AGENTS.md says throwaway scripts belong there) or delete them.

---

**Verdict:** Fix 1 and 2 first. Both make the bot believe something about a real-money position that isn't true. 3 and 4 are each a few lines and can go in the same change.

**Lean:** about -2,000 lines and -0 dependencies possible (mostly #11, plus about -80 from #8).

**Not checked:** I didn't read the other 9 strategies, `core/firestore_client.py` (journal writes), notifications, `core/coin_scanner.py`, `backtest/engine.py` and the reporter in depth, `run_portfolio_backtest.py`, `scripts/`, `scratch/` or deploy. I ran only `tests/unit` (36 passed); I ran nothing against the live API.

Want me to fix findings 1–4, each with its own offline unit test?