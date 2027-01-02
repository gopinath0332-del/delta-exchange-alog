# Live Strategy Reference — Donchian Channel Multi-Coin Portfolio

This document describes the active live trading strategy, entry/exit rules, position sizing (lot calculation), risk controls, and backtesting model as currently configured in the repository.

> **Maintenance Note:** Any code or configuration change affecting strategy logic, entry/exit rules, indicators, position sizing/caps, or the active coin list **must** be reflected in this document immediately.

---

## 1. Strategy Overview & Active Portfolio

- **Strategy:** `donchian_channel` ([donchian_strategy.py](../strategies/donchian_strategy.py))
- **Mode:** `live` (`trade_mode: "Both"` — Long & Short)
- **Candle Type:** Heikin Ashi (`90` days historical warmup so iterative HA Open converges)
- **Leverage:** `5x` across all Donchian coins
- **Settlement Asset:** `USD`
- **Order Kill Switch:** `ENABLE_ORDER_PLACEMENT` in `config/.env` (must be `true` to place live orders)
- **Launch Command:** `python run_terminal.py --multi-coin donchian_channel --non-interactive`

### Active Multi-Coin Portfolio ([settings.yaml](../config/settings.yaml))

| Symbol | Timeframe | Candle Type | Leverage |
| :--- | :---: | :---: | :---: |
| `RIVERUSD` | `1h` | Heikin Ashi | `5x` |
| `BEATUSD` | `1h` | Heikin Ashi | `5x` |
| `BTWUSD` | `1h` | Heikin Ashi | `5x` |
| `ZECUSD` | `2h` | Heikin Ashi | `5x` |
| `AINUSD` | `2h` | Heikin Ashi | `5x` |
| `WLDUSD` | `2h` | Heikin Ashi | `5x` |
| `SKYAIUSD` | `2h` | Heikin Ashi | `5x` |
| `AIOTUSD` | `2h` | Heikin Ashi | `5x` |
| `HUSD` | `2h` | Heikin Ashi | `5x` |
| `EVAAUSD` | `4h` | Heikin Ashi | `5x` |

**Portfolio changed by the user on 2027-01-02** to the top 10 of a 12-month ranking of all Delta coins. In: `ZECUSD`, `AINUSD`, `BTWUSD`. Out: `PIUSD`, `KITEUSD`, `SOXLBUSD`. New timeframes: `EVAAUSD` `2h` to `4h`, `SKYAIUSD` `1h` to `2h`. The ranking is hindsight: top tens picked the same way earlier made -31%, +25% and +37% in the next six months. Evidence: [donchian_top10_results.md](../scratch/donchian_top10_results.md) and [donchian_top10_portfolio_results.md](../scratch/donchian_top10_portfolio_results.md).

A coin taken off this list is no longer managed after a restart: an open trade keeps only its exchange stop, without trailing stop, partial profit or channel exit. Close it, or wait until it is flat, before restarting.

The master service (ID `20`) warns once when a coin in `multi_coin` gets thin: a typical (median) day of the last 15 below $2,00,000. It only informs; trading goes on. See [coin_scanner_architecture.md](coin_scanner_architecture.md).

`strategies/momentum_rotation.py` and `run_momentum_rotation.py` are **research only**: in the backtests of 2026-12-26 the long version lost 99.8% and the four short versions 78% to 96%, and the live bot cannot start it.

---

### Disabled: EMA + Supertrend on `ENAUSD` and `SUIUSD` (live 2026-12-29 to 2027-01-02)

**Disabled by the user on 2027-01-02.** Its coin list in `multi_coin.ema_supertrend` is empty, so the bot neither opens nor closes these trades. A trade still open at the restart has no stop on the exchange and nothing manages it: close it first, or add a stop on Delta. The rules below apply only if it is enabled again.

`ema_supertrend` ([ema_supertrend_strategy.py](../strategies/ema_supertrend_strategy.py)) trades `ENAUSD` on `2h` and `SUIUSD` on `4h`, long and short. It is the Pine file [crude-oil-mini-EMA-Supertrend.pine](../pine/crude-oil-mini-EMA-Supertrend.pine) with the user's crude oil settings. Sections 2 to 4 below do not apply to it.

| Item | Rule |
| :--- | :--- |
| Candles | Standard (not Heikin Ashi), `160` days of history. Stay under 2,000 candles: the API client repeats candles beyond that |
| Long entry | On two closed candles in a row: close above EMA `200`, Supertrend (ATR `10`, factor `13`) up, EMA `20` above EMA `50`, and EMA 200 has moved at least `0.5` x ATR(20) in `20` candles. Short entry is the mirror image |
| Late entry | The rule is a state, not a cross. If the conditions already hold when the bot starts, it enters on its first cycle |
| Partial | Half closes once at `5.5` x ATR(10) from the fill, with a market order on the live price, checked every 10 minutes. A shorter spike is missed; the backtest fills at the level |
| Exit | A candle closes on the other side of EMA 200 while Supertrend is against the trade too. An opposite signal does not reverse the trade |
| Same day | After a full exit, also a manual close or a liquidation, there is no new entry until the next UTC day. After that it can enter again if the conditions still hold |
| Failed order | An entry that fails (no margin left, leverage refused) is tried again every 10 minutes, with an alert each time, as long as the conditions hold |
| Stop-loss, milestones | **None**, as in the Pine file |
| Leverage | ENA `2x` (deepest move against a backtest trade: 28%). SUI `1x`: in October 2025 price went 83% against a long, and 2x would have liquidated what was left of it. Do not raise either |
| Size | Same formula as section 5 with ATR(10), even contracts. Margin cap `7%` of the wallet each = a position of at most `14%` (ENA) and `7%` (SUI) |
| Risk | With no stop, 1.5% is not the most a trade can lose. A liquidation loses the margin left in the trade: up to `7%` of the wallet. If the bot is down, nothing on the exchange closes the position before that |
| Restart | The trade, its target, whether half is out, and the blocked day are saved in `data/state/`. A position the bot has no saved state for is adopted without a target |
| Start | The master service (strategy ID `20`) starts it. ID `14` runs Donchian only |

The ten live Donchian coins can together lock up to `70%` of the wallet as margin (`84%` with these two). `max_portfolio_margin_pct: 0.80` is only enforced in the backtest. Evidence: [ema_supertrend_results.md](../scratch/ema_supertrend_results.md). `ENAUSD` and `SUIUSD` must not be added to another strategy: Delta keeps one net position per coin. If the leverage cannot be set on Delta, the entry is skipped with a Discord alert.

**Not live:** `ema_trend` (long-only EMA 50/100 cross on `VVVUSD` 4h) was live from 2026-12-26 until the user removed it on 2026-12-29. The bot no longer opens or closes `VVVUSD` trades.

**Not live:** `adaptive_rsi` exists for backtests only and cannot be started by the bot. See [adaptive_rsi_strategy.md](adaptive_rsi_strategy.md).

---

## 2. Indicators & Signal Basis

All indicators are computed on the **Heikin Ashi** candle series in [donchian_strategy.py](../strategies/donchian_strategy.py):

| Indicator | Parameter | Formula / Definition |
| :--- | :--- | :--- |
| **Upper Donchian Channel** (long entry) | `enter_period: 9` | Rolling max of HA `high` over `9` bars (checked against previous closed bar `upper_prev`) |
| **Lower Donchian Channel** (long exit, short entry) | `exit_period: 9` | Rolling min of HA `low` over `9` bars (checked against previous closed bar `lower_prev`) |
| **Short Exit Channel** | `short_exit_period: 20` | Rolling max of HA `high` over `20` bars (checked against previous closed bar `short_exit_prev`). Defaults to `enter_period` if left out |
| **ATR** | `atr_period: 16` | Exponentially weighted moving average (`ewm(span=16, adjust=False)`) of True Range |
| **Trend EMA** | `ema_length: 100` | `ewm(span=100, adjust=False)` on `ema_source: "close"` |

**Bands changed by the user on 2027-01-01:** long entry from `20` to `9` bars; the other three bands are as before (long exit `9`, short entry `9`, short exit `20`). One year on the ten coins live until 2027-01-02: +603% against +496%, but it was behind in the second half (+149% against +159%) and lost more on random coins. Evidence: [donchian_grid_results.md](../scratch/donchian_grid_results.md).

---

## 3. Entry Rules

Entries are evaluated **only on closed candles** when `current_position == 0`:

### Long Entry (`ENTRY_LONG`)
- `allow_long` is `True` (`trade_mode` is `"Long"` or `"Both"`)
- `close_closed >= upper_prev` (closed HA close breaks above/equals the 9-bar upper channel of the previous bar)
- `close_closed > ema_closed` (price is above the 100-EMA trend filter)

### Short Entry (`ENTRY_SHORT`)
- `allow_short` is `True` (`trade_mode` is `"Short"` or `"Both"`)
- `close_closed <= lower_prev` (closed HA close breaks below/equals the 9-bar lower channel of the previous bar)
- `close_closed < ema_closed` (price is below the 100-EMA trend filter)
- `min_long_days: 0` (duration gate disabled; shorts can trigger immediately without waiting on prior long duration)

### Initial Levels Set on Entry
Upon entry (and recalculated from the actual exchange execution price `exec_price` in [core/runner.py](../core/runner.py)):
- **Partial TP Level:**
  - Long: `entry_price + (ATR * 6.0)` (`atr_mult_tp: 6.0`)
  - Short: `entry_price - (ATR * 6.0)`
- **Initial Trailing Stop Level:**
  - Long: `entry_price - (ATR * 2.0)` (`atr_mult_trail: 2.0`)
  - Short: `entry_price + (ATR * 2.0)`

---

## 4. Exit Rules

When in an active position (`current_position != 0`), exits are checked in the following order:

1. **Trailing Stop Ratchet & Trigger (Raw Candle-Close):**
   - Each closed bar ratchets the trailing stop monotonically on the HA close:
     - **Long:** `new_stop = close_closed - (ATR * 2.0)`; updated only if `new_stop > trailing_stop_level`.
     - **Short:** `new_stop = close_closed + (ATR * 2.0)`; updated only if `new_stop < trailing_stop_level`.
   - **Trigger (`trail_stop_on_raw_close: true`):** Evaluated against the **raw (standard) closed candle close** (`raw_close_closed`) rather than the lagging Heikin Ashi close:
     - **Long:** `raw_close_closed <= trailing_stop_level` → `EXIT_LONG`.
     - **Short:** `raw_close_closed >= trailing_stop_level` → `EXIT_SHORT`.

2. **Partial Take Profit (Live Tick Price):**
   - `enable_partial_tp: true`, `partial_pct: 0.5` (`50%` of position).
   - Fires **immediately** on live price (`current_price`, without waiting for candle close) if `not partial_exit_done`.
     `current_price` is the **raw** close of the forming candle (`raw_close`), not the smoothed Heikin Ashi close:
     - **Long:** `current_price >= tp_level` → `PARTIAL_EXIT` (closes 50% of contracts).
     - **Short:** `current_price <= tp_level` → `PARTIAL_EXIT` (closes 50% of contracts).

3. **Channel Breakdown / Breakout Exit (Closed Candle):**
   - **Long:** `close_closed <= lower_prev` → `EXIT_LONG` (closes remaining position).
   - **Short:** `close_closed >= short_exit_prev` (20 bars) → `EXIT_SHORT` (closes remaining position).

4. **Hard Exchange Stop-Loss (`stop_loss_pct: 0.25`):**
   - Places an intra-candle exchange bracket stop-market order on entry at `25%` of margin (`5.0%` raw price move at `5x` leverage), recalculated to the actual exchange fill price in [core/trading.py](../core/trading.py).
   - **Long:** `fill_price * (1 - 0.25 / leverage)` | **Short:** `fill_price * (1 + 0.25 / leverage)`.
   - **If the bracket order fails:** it is retried once after 2 seconds. If it fails again, the new position is closed at once with a `reduce_only` market order (Discord alert "Stop-Loss Failed … position closed"); the next cycle's reconciliation journals that exit with the real PnL. If the emergency close also fails, an `URGENT` alert asks for a manual close. A position is never left open without an exchange stop silently.

5. **Disabled / Optional Exits (Current Settings):**
   - `pnl_exit_pct: null` (forced PnL % exit disabled so trends can run)
   - `enable_profit_milestones: false` (strategy override disables the global 50% milestone so full remaining size rides trends)

6. **Failed Exit Retry ([core/runner.py](../core/runner.py)):**
   - If an exit order fails (e.g. API timeout), the action is stored as `pending_exit_action`. On the next 10-minute cycle, if the exchange position is still open, the same exit is sent again as a **real market order** and the strategy state is updated on success.
   - A retry that fails again is stored again, so the close is retried every cycle until it succeeds or the exchange shows the position flat.
   - A pending full exit takes priority over a partial TP or milestone exit fired in the same cycle.

---

## 5. Lot Size (Position Size) Calculation

Position sizing is handled by `calculate_position_size` in [core/trading.py](../core/trading.py) using `sizing_method: "fractional"`.

### Step 1: Fetch Account Equity
In live trading (`execute_strategy_signal` in [core/trading.py](../core/trading.py)), total wallet `balance` for `settlement_asset: "USD"` is fetched from Delta Exchange (`client.get_wallet_balance()`).
If the wallet call fails, the `USD` balance is missing, or sizing errors, the entry is **skipped** (Discord alert "Entry Skipped") — it never falls back to a default 1–2 contract size.

### Step 2: ATR-Based Risk Sizing
$$\text{Risk Amount} = \text{Equity} \times \text{risk\_pct\_per\_trade}$$
$$\text{Base Size (contracts)} = \frac{\text{Risk Amount}}{\text{ATR} \times \text{atr\_margin\_multiplier} \times \text{contract\_value}}$$

Current parameters from [settings.yaml](../config/settings.yaml):
- `risk_pct_per_trade`: `0.015` (`1.5%` of wallet equity per trade; e.g., `$15` on a `$1,000` wallet)
- `atr_margin_multiplier`: `2.0`
- `contract_value`: fetched from exchange product metadata (e.g., `1.0`, `0.001`, etc.)

### Step 3: Integer & Partial-TP Even Rounding
- Truncate `base_size` to `int(base_size)`.
- Because `enable_partial_tp = true`, position size is rounded **up** to the nearest **even** integer (minimum `2` contracts) so a `50%` partial exit leaves an exact integer contract count.

### Step 4: Dual Margin Safety Cap
The actual margin required for the trade is:
$$\text{Actual Margin} = \frac{\text{Position Size} \times \text{Price} \times \text{contract\_value}}{\text{Leverage}}$$

Two caps are applied (`min` of both):
1. **Dynamic Percentage Cap:**
   $$\text{Dynamic Cap} = \text{Equity} \times \text{fractional\_margin\_cap} \times \text{atr\_margin\_cap\_multiplier}$$
   With `fractional_margin_cap: 0.07` (`7%`) and `atr_margin_cap_multiplier: 1`:
   - At `$1,000` wallet → max **`$70`** margin per trade (`$350` notional at `5x`).
   - At `$10,000` wallet → max **`$700`** margin per trade (`$3,500` notional at `5x`).
2. **Hard Dollar Cap (`max_margin_usd`):**
   - `max_margin_usd: 1000.0` caps margin at **`$1,000` per trade** (`$5,000` notional at `5x`).
   - Once the shared wallet exceeds `$14,285.71` (`$1,000 / 0.07`), `max_margin_usd` keeps per-trade margin at `$1,000` to protect against altcoin orderbook slippage and concentration risk.

If `Actual Margin > max_allowed_margin`, `position_size` is capped down to:
$$\text{Capped Size} = \left\lfloor \frac{\text{max\_allowed\_margin} \times \text{Leverage}}{\text{Price} \times \text{contract\_value}} \right\rfloor$$
and rounded **down** to the nearest even integer (minimum `2` contracts when `enable_partial_tp = true`).

---

## 6. Backtesting Framework & Realistic Execution Model

Run the portfolio backtest with:
```powershell
.\venv\Scripts\python.exe run_portfolio_backtest.py --reports-dir reports/portfolio_realistic
```

The backtester ([run_portfolio_backtest.py](../run_portfolio_backtest.py), [backtest/engine.py](../backtest/engine.py), [backtest/portfolio_engine.py](../backtest/portfolio_engine.py)) models:
- **HA Signals + Raw OHLC Fills:** Signals run on Heikin Ashi candles, while entries, exits, MAE/MFE, and mark-to-market curves execute on actual raw OHLC prices. The partial TP triggers when the **raw** high (long) or raw low (short) reaches `tp_level`, matching the live raw-price trigger; the HA high/low is not used for it.
- **Entry Fill & Hard Stop:** entries fill at the raw close of the signal bar, and the stop, TP and initial trail are measured from that fill (as live recalculates them from the exchange fill). The `25%` hard stop triggers on the **raw** low (long) / raw high (short) and fills at the stop price, or at the raw open when the bar opens beyond the stop (gap). Losses are **not** capped at `25%`: slippage, fees and gaps can make a stopped trade lose more, as on the exchange.
- **Taker Fee + Size-Dependent Slippage:** `commission: 0.0005` (`0.05%` per side) + `slippage_base: 0.0010` (`0.10%` per side) + `0.0005` per `$2,500` notional above `$2,500`.
- **Funding:** with `funding_enabled: true`, every open position accrues Delta's historical hourly funding (`FUNDING:<SYMBOL>`, saved in `../backtest-data/crypto-futures/delta_funding_1H/`): one eighth of the quoted 8-hour rate per hour on the entry notional; longs pay a positive rate, shorts receive it. Coins with no funding file log a warning and pay none.
- **Liquidity Limit:** `volume_participation_max: 0.05` caps each entry's notional at `5%` of the coin's average dollar volume per bar over the last `volume_lookback_bars: 20` bars (volume x close x contract value), keeping even contracts for partial TP; an entry that would be under the minimum size is skipped. Live sizing does **not** have this limit yet.
- **Chronological Shared-Wallet Pool:** `SharedWalletPortfolioEngine` simulates all portfolio coins together on one `$1,000` wallet, tracking locked margin across concurrent positions (`max_portfolio_margin_pct: 0.80`) and enforcing `max_margin_usd: 1000.0`.
