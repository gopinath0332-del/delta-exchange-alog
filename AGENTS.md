# AGENTS.md — Delta Exchange Algorithmic Trading Platform

Single source of truth for AI coding agents (Claude Code, Codex, Copilot, Cursor, Gemini…) working in
this repository. `CLAUDE.md` and `.github/copilot-instructions.md` only point here.

This is a **real-money** crypto futures bot for Delta Exchange (India). Treat every live-trading path
as production code.

---

## 0. Safety rules (read first)

1. **Never start the live bot** (`run_terminal.py`, `start.py`, `main.py live`, anything under
   `service/` or `scripts/*bots*.sh`) unless the human explicitly asks in this session. The local
   `config/.env` targets **production** (`DELTA_ENVIRONMENT=production`).
2. **`ENABLE_ORDER_PLACEMENT`** in `config/.env` is the **only** kill switch for real orders. Never
   change it, bypass it, or mock it in production code paths.
3. **Secrets — never read, print, copy or commit:** `config/.env`,
   `config/firestore-service-account.json`, `config/*firebase-adminsdk*.json`. Use
   `config/.env.example` to learn variable names.
4. **Importing `core.config` has side effects:** `get_config()` loads `config/.env` and initialises the
   real Firebase/Firestore client. `run_terminal.py --help` already connects to Firestore. Unit tests
   must patch `get_config` (see `tests/unit/test_mae_mfe.py`) instead of touching real services.
5. **Only run `tests/unit/` by default.** Top-level `tests/test_firestore*.py`, `test_futures_api.py`,
   `test_specific_symbols.py`, `debug_*.py` hit the live Delta API and/or **write to production
   Firestore**. Run them only when the human asks.
6. **Never `git commit` or `git push`** — reserved for the human developer.
7. Do not run `scripts/` maintenance tools (`fix_*`, `cleanup_*`, `deduplicate_*`, `backfill_*`,
   `robust_reconcile.py`, …) — they mutate the production Firestore trade journal.
8. Never leave temporary parameter overrides in `config/settings.yaml`.

---

## 1. Environment & commands

The project is developed on **macOS (zsh)** and **Windows (PowerShell)** and deployed to a
**Raspberry Pi** via systemd units in `service/`. Always use the project virtualenv.

| | macOS / Linux | Windows PowerShell |
| :--- | :--- | :--- |
| Python | `venv/bin/python` | `.\venv\Scripts\python.exe` |
| Command chaining | `&&` | `;` |

Commands below use the macOS form; swap the interpreter on Windows.

```bash
# Unit tests: fast (<1s), offline, safe. Run after ANY sizing/config/engine/strategy change.
venv/bin/python -m pytest tests/unit -v --no-cov

# Focused sizing test (mandatory after sizing / config / engine changes)
venv/bin/python -m pytest tests/unit/test_position_sizing.py -v --no-cov

# Portfolio backtest with realistic shared-wallet simulation (needs historical CSVs, see below)
venv/bin/python run_portfolio_backtest.py --reports-dir reports/portfolio_realistic

# Walk-forward & slippage stress test
venv/bin/python run_stress_test.py

# Lint / format (line length 100, black + isort profile "black")
make format && make lint
```

A bare `pytest` (or `make test`) runs only `tests/unit` (`testpaths` in `pyproject.toml`).
`make test-integration` runs everything, including live-API / production-Firestore tests — human
only. `pyproject.toml` adds `--cov` to every run (writes `htmlcov/`); pass `--no-cov` for speed.

**Live bot (human only — see §0):** `run_terminal.py --strategy <ID> --non-interactive`. Strategy IDs
are defined in `run_terminal.py`; the live Donchian multi-coin portfolio is **ID 14**, the master
all-strategies service is **ID 20**.

### Historical backtest data

CSV files (`<SYMBOL>_<tf>.csv`) live outside the repo. Backtest scripts resolve the data root as:
`--data-folder` argument → `BACKTEST_DATA_ROOT` env var → `../backtest-data/crypto-futures`
(shared folder next to the repo, with `delta_crypto_data_1H/` and so on directly inside). If the data is absent,
say so rather than fabricating backtest results.

---

## 2. Repository map

| Area | Path | Purpose |
| :--- | :--- | :--- |
| Config (YAML) | [config/settings.yaml](config/settings.yaml) | Strategy params, risk limits, backtest fees/slippage, `multi_coin` & `single_coin` lists |
| Config (schema) | [core/config.py](core/config.py) | Pydantic models; `get_config()` singleton (env overrides YAML) |
| Live sizing & execution | [core/trading.py](core/trading.py) | `calculate_position_size`, `get_trade_config`, `execute_strategy_signal` |
| Live runner | [core/runner.py](core/runner.py) | Multi/single-coin polling loop, reconciliation, order execution, strategy selection |
| Strategy base | [strategies/base_strategy.py](strategies/base_strategy.py) | State persistence, milestones, MAE/MFE, `calculate_indicators` / `check_signals` / `run_backtest` contract |
| Active strategy | [strategies/donchian_strategy.py](strategies/donchian_strategy.py) | Live `donchian_channel` (HA candles, 20/9 channels, 100-EMA, raw-close ATR trail, partial TP) |
| Second strategy | [strategies/ema_trend_strategy.py](strategies/ema_trend_strategy.py) | Live `ema_trend` on `VVVUSD` 4h only (long-only EMA 50/100 cross above EMA 200, no stop, 2x) |
| Third strategy | [strategies/ema_supertrend_strategy.py](strategies/ema_supertrend_strategy.py) | Live `ema_supertrend` on `ENAUSD` 2h (2x) and `SUIUSD` 4h (1x): EMA 200 + EMA 20/50 + Supertrend 10/13, long and short, half out at 5.5 ATR, no stop |
| Exchange API | [api/rest_client.py](api/rest_client.py), [api/rate_limiter.py](api/rate_limiter.py) | `DeltaRestClient` wrapper; built-in rate limiting |
| Trade journal | [core/firestore_client.py](core/firestore_client.py), [core/persistence.py](core/persistence.py) | Firestore journaling, local state in `data/state/` |
| Notifications | [notifications/](notifications/) | Discord / email alerts |
| Single-coin backtest | [backtest/engine.py](backtest/engine.py) | `BacktestEngine`, raw OHLC mapping (`map_ha_trades_to_raw_ohlc`), slippage helpers |
| Shared-wallet backtest | [backtest/portfolio_engine.py](backtest/portfolio_engine.py) | `SharedWalletPortfolioEngine` (chronological, locked margin pool, `$1k` cap) |
| Portfolio runner | [run_portfolio_backtest.py](run_portfolio_backtest.py) | Runs all `multi_coin.donchian_channel` symbols + HTML dashboard |
| Strategy reference | [docs/live_strategy_guide.md](docs/live_strategy_guide.md) | Human-readable entry / exit / sizing rules of the live strategy |
| Pine sources | [pine/](pine/) | TradingView originals the Python strategies are ported from |
| Unit tests | [tests/unit/](tests/unit/) | Offline tests — the only suite agents run by default |
| Scratch | [scratch/](scratch/) | One-off research scripts. Not production; don't import from it; may be stale |
| Deployment | [service/](service/), [deploy.sh](deploy.sh), [docs/deploy_rpi.md](docs/deploy_rpi.md) | Raspberry Pi systemd units |

Other docs in `docs/` and `TODO.md` are historical design notes and may be out of date; the code and
`config/settings.yaml` win when they disagree.

---

## 3. Critical decisions & invariants (do not break)

`config/settings.yaml` is the source of truth for values; the list below records **why** they are set.

1. **Position sizing & hard `$1,000` cap** (`risk_management`):
   - `sizing_method: "fractional"`, `risk_pct_per_trade: 0.015`, `fractional_margin_cap: 0.07`,
     `atr_margin_cap_multiplier: 1`, `settlement_asset: "USD"`, **`max_margin_usd: 1000.0`**,
     `max_portfolio_margin_pct: 0.80`.
   - `max_margin_usd` stops compounding from pushing single-trade margin above `$1,000` (`$5,000`
     notional at `5x`) into illiquid altcoin order books. Live (`execute_strategy_signal`) **and**
     both backtest engines must enforce it.
   - **Even contract rounding:** when `enable_partial_tp` is true, `calculate_position_size` must
     return an **even** integer `>= 2` so 50% partial exits split cleanly.
2. **Active live strategy (`strategies.donchian_channel`):**
   - `enable_partial_tp: true`, `partial_pct: 0.5` at `atr_mult_tp: 6.0 × ATR` on live tick price.
   - `stop_loss_pct: 0.25` — intra-candle exchange bracket stop at 25% of margin (5% raw move at 5x),
     recalculated to the actual fill price.
   - `pnl_exit_pct: null`, `enable_profit_milestones: false` — intentionally disabled so winning
     trend trades are not cut early (the global `risk_management.enable_profit_milestones: true` is
     overridden per strategy).
   - `trail_stop_on_raw_close: true`; `historical_days: 90` (needed for Heikin Ashi `Open` convergence).
   - **Second live strategy (`ema_trend`, `VVVUSD` 4h, since 2026-12-26):** no stop-loss, partial TP or
     milestone, by the user's decision. Keep `leverage: 2`: without a stop, 5x would have been liquidated in
     4 to 6 of 15 backtest trades. An entry is skipped if the leverage cannot be set. Never put a coin in two
     strategies: Delta keeps one net position per coin.
   - **Third live strategy (`ema_supertrend`, `ENAUSD` 2h and `SUIUSD` 4h, since 2026-12-29):** no stop-loss. Keep
     `leverage: 2` on ENA and `1` on SUI: SUI once went 83% against a long, which 2x does not survive. Keep
     `historical_days: 160`: `get_historical_candles` returns repeated candles from 2,000 per request on.
3. **Adding a coin:** add it under `single_coin` **and** `multi_coin.donchian_channel.symbols` (if it
   joins the live portfolio) in `config/settings.yaml`, then update the portfolio list in
   `docs/live_strategy_guide.md`.
4. **Adding a strategy:** subclass `BaseStrategy`, add a branch to the strategy-name `if/elif` chain in `core/runner.py`
   and, if launchable, in the strategy list in `run_terminal.py`; add its params under `strategies:`
   in `settings.yaml`; add offline unit tests in `tests/unit/`.
5. **Realistic backtesting standards:**
   - **HA signals + raw OHLC fills:** never fill on smoothed HA prices; call
     `BacktestEngine.run(df, raw_df=raw_df)`.
   - **Fees & slippage:** `commission: 0.0005` + `slippage_base: 0.0010` + size-dependent impact
     (`slippage_impact_rate: 0.0005` per `$2,500` notional above `slippage_impact_threshold_usd: 2500`).
   - **Funding & liquidity:** backtests charge historical funding (`funding_enabled`) and cap notional
     at `volume_participation_max` of average bar dollar volume (`backtest/market_costs.py`).
   - **Shared wallet:** judge results by `SharedWalletPortfolioEngine` output, not isolated per-coin
     compounding.

---

## 4. Code conventions

- **Config:** always `from core.config import get_config`; never instantiate `Config`. Secrets go in
  `.env`, domain params in `settings.yaml`.
- **Logging:** `structlog` via `logger = get_logger(__name__)` from `core.logger`; log with key-value
  context: `logger.info("Order placed", symbol=symbol, size=size)`.
- **Exchange API:** go through `DeltaRestClient` (`_make_request` / `_make_direct_request`) so rate
  limiting (150 req / 5 min) applies; never call Delta with raw `requests`. Many endpoints need the
  integer `product_id`, not just the symbol. Candle history paginates at 2,000 per request.
- **Exceptions:** raise/catch the specific types in `core/exceptions.py` (`APIError`,
  `RateLimitError`, `TradingError`, `InsufficientFundsError`, …); no bare `except:`.
- **Timeframes:** `5m`, `15m`, `1h`, `2h`, `4h`, `1d` style strings only.
- **Style:** type hints on signatures, Google-style docstrings for public APIs, black/isort with line
  length 100. Match the surrounding file; don't reformat unrelated code.
- **Tests:** new logic gets an offline test in `tests/unit/` using synthetic DataFrames and a patched
  `get_config` — no network, no Firestore, no CSV dependencies.

---

## 5. Definition of done (mandatory for agents)

- **Update the strategy guide:** any change to strategy logic, entry/exit rules, indicators,
  sizing/caps, fees/slippage, or active portfolio coins (in `strategies/`, `config/settings.yaml`,
  `core/trading.py`, `core/runner.py`, `backtest/`) **must** update
  [docs/live_strategy_guide.md](docs/live_strategy_guide.md) — and this file if an invariant or command
  changes — in the same task.
- **Verify:** run `venv/bin/python -m pytest tests/unit -v --no-cov` and report the real result.
- **Report backtests honestly:** state the data range, symbols and settings used; never invent numbers.
- `config/settings.yaml` is back to its intended values; no stray files in the repo root (use
  `scratch/` or the system temp dir for throwaway scripts).
- Leave committing and pushing to the human.

## Shared backtest data (mandatory)

Market data for backtests is shared by all projects in `../backtest-data/`, next to this repo. Read `../backtest-data/README.md` before downloading or looking for price history. Save new downloads there with meaningful folder names and add a README row. Keep results, state and keys in this project, and never point a live bot at that folder.
