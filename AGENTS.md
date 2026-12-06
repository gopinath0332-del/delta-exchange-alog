# AGENTS.md — Delta Exchange Algorithmic Trading Platform

Guidance for AI coding agents working in this repository.

---

## 1. Environment & Commands

- **OS / Shell:** Windows PowerShell (use `;` instead of `&&`).
- **Python Environment:** Always use the project virtual environment: `.\venv\Scripts\python.exe`
- **Historical Backtest Data:** `D:\Workspace\crypto-backtest-data`
- **Run Unit Tests:**
  ```powershell
  .\venv\Scripts\python.exe -m pytest tests\unit\test_position_sizing.py -v
  ```
- **Run Portfolio Backtest (with realistic shared-wallet simulation):**
  ```powershell
  .\venv\Scripts\python.exe run_portfolio_backtest.py --reports-dir reports/portfolio_realistic
  ```
- **Run Walk-Forward & Slippage Stress Tests:**
  ```powershell
  .\venv\Scripts\python.exe run_stress_test.py
  ```
- **Run Live Multi-Coin Bot:**
  ```powershell
  .\venv\Scripts\python.exe run_terminal.py --multi-coin donchian_channel --non-interactive
  ```

---

## 2. Key Architecture & Files

| Area | File | Purpose |
| :--- | :--- | :--- |
| **Config (YAML)** | [config/settings.yaml](file:///d:/Workspace/delta-exchange-alog/config/settings.yaml) | Strategy params, risk limits, backtest fees/slippage, `multi_coin` & `single_coin` lists |
| **Config (Schema)** | [core/config.py](file:///d:/Workspace/delta-exchange-alog/core/config.py) | Pydantic models (`BacktestingConfig`, `RiskManagementConfig`) |
| **Live Execution & Sizing** | [core/trading.py](file:///d:/Workspace/delta-exchange-alog/core/trading.py) | `calculate_position_size`, `get_trade_config`, `execute_strategy_signal` |
| **Live Runner** | [core/runner.py](file:///d:/Workspace/delta-exchange-alog/core/runner.py) | Multi-coin / single-coin polling loop, reconciliation, order execution |
| **Active Strategy** | [strategies/donchian_strategy.py](file:///d:/Workspace/delta-exchange-alog/strategies/donchian_strategy.py) | Live `donchian_channel` strategy (HA candles, 20/9 channels, 100-EMA, raw-close ATR trail + partial TP) |
| **Single-Coin Backtest** | [backtest/engine.py](file:///d:/Workspace/delta-exchange-alog/backtest/engine.py) | `BacktestEngine`, raw OHLC mapping (`map_ha_trades_to_raw_ohlc`), slippage helpers |
| **Shared-Wallet Backtest** | [backtest/portfolio_engine.py](file:///d:/Workspace/delta-exchange-alog/backtest/portfolio_engine.py) | `SharedWalletPortfolioEngine` (chronological, locked margin pool, `$1k` cap) |
| **Portfolio Runner** | [run_portfolio_backtest.py](file:///d:/Workspace/delta-exchange-alog/run_portfolio_backtest.py) | Runs all `multi_coin.donchian_channel` symbols + HTML dashboard + shared-wallet summary |
| **Strategy Reference** | [docs/live_strategy_guide.md](file:///d:/Workspace/delta-exchange-alog/docs/live_strategy_guide.md) | Full human-readable reference of current live entry, exit, and lot sizing rules |

---

## 3. Critical Decisions & Invariants (Do Not Break)

1. **Order Execution Kill Switch:**
   - `ENABLE_ORDER_PLACEMENT` in `config/.env` is the **only** kill switch for real order placement. Never bypass or mock it in production paths.
2. **Position Sizing & Hard `$1,000` Cap:**
   - Active sizing uses `sizing_method: "fractional"`, `risk_pct_per_trade: 0.015` (1.5%), `fractional_margin_cap: 0.07` (7%), `atr_margin_cap_multiplier: 1`, `settlement_asset: "USD"`, and **`max_margin_usd: 1000.0`**.
   - **Why `max_margin_usd: 1000.0`:** Prevents compounding from scaling single-trade margin above `$1,000` (`$5,000` notional at `5x`) into illiquid altcoin orderbooks. Both live (`execute_strategy_signal`) and backtest engines enforce it.
   - **Even Contract Rounding:** When `enable_partial_tp = True`, `calculate_position_size` must return an **even** integer `>= 2` so 50% partial exits split cleanly.
3. **Active Live Strategy (`donchian_channel`):**
   - `enable_partial_tp: true` (`50%` exit at `6.0 × ATR` on live tick price) — kept enabled for higher win rate, lower drawdown, and better Sharpe across the portfolio.
   - `pnl_exit_pct: null`, `stop_loss_pct: null`, `enable_profit_milestones: false` — intentionally disabled so winning trend trades are not cut early.
   - `historical_days: 90` — required for iterative Heikin Ashi `Open` convergence.
4. **Adding a New Coin:**
   - Whenever adding a coin, add it under `single_coin` **and** `multi_coin.donchian_channel.symbols` (if part of the live portfolio) in [config/settings.yaml](file:///d:/Workspace/delta-exchange-alog/config/settings.yaml).
5. **Realistic Backtesting Standards:**
   - **HA Signals + Raw OHLC Fills:** Never evaluate backtest fills on smoothed HA prices; pass `raw_df` to `BacktestEngine.run(df, raw_df=raw_df)` so fills use real OHLC prices.
   - **Fees & Slippage:** `commission: 0.0005` (`0.05%`) + `slippage_base: 0.0010` (`0.10%`) + size-dependent market impact (`slippage_impact_rate: 0.0005` per `$2,500` notional above `$2,500`).
   - **Shared Wallet:** Always check `SharedWalletPortfolioEngine` output (which enforces `max_portfolio_margin_pct: 0.80` locked margin across concurrent positions) rather than relying solely on isolated per-coin compounding.

---

## 4. Mandatory Documentation & Maintenance Rules for AI Agents

- **Always Update Strategy Documentation:** Any change to strategy logic, entry/exit rules, indicators, sizing/caps, fees/slippage, or active portfolio coins (in `strategies/`, `config/settings.yaml`, `core/trading.py`, or `core/runner.py`) **MUST** also update [docs/live_strategy_guide.md](file:///d:/Workspace/delta-exchange-alog/docs/live_strategy_guide.md) (and this `AGENTS.md` if invariants/commands change) in the same task.
- **Never commit or push** (`git commit` / `git push` are strictly reserved for the human developer).
- **Verify before finishing:** Run `.\venv\Scripts\python.exe -m pytest tests\unit\test_position_sizing.py -v` after any sizing/config/engine change, and never leave temporary parameter overrides in `config/settings.yaml`.
