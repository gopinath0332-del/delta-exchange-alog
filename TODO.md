# Delta Exchange Trading Platform - TODO List

## Project Status: Foundation Complete ✅

The core infrastructure is built and tested. This document tracks remaining features to implement.

---

## 📌 Planned for the Future

### Adaptive RSI strategy (live version)

**Status**: To implement in future (user decision 2026-12-27). Backtest-only code exists; not approved for live yet.

- [x] Backtest class, unit tests and shared-wallet test
- [ ] Choose the coins by a fixed rule, and the leverage
- [ ] Write `check_signals`, then paper trade with the rules unchanged
- [ ] Get the user's explicit OK before any live order

Rules, results and full checklist: [docs/adaptive_rsi_strategy.md](docs/adaptive_rsi_strategy.md), section 5.

### Mean reversion strategy (full method, monthly refit)

**Status**: To implement in future (user decision 2026-12-27). No code in this repo yet; not approved for live.

**Idea**: when price stretches too far from its 1-hour average, bet that it comes back.

**Rules as tested** (closed 1-hour UTC candles, long and short):

1. **Coins**, on the 1st of each month: average volume of $1 million a day over 20 days and 600 hours of history. Cut the
   last 180 days of closes into 3% bricks, skip coins with under 30, and keep the third that reverses direction most often.
2. **Settings**, same day, per coin: test EMA 50 / 100 / 200, band 3 / 4 / 5 / 6 / 8 x ATR (same length as the EMA) and stop
   2 / 2.5 / 3 x the target distance on trades closed in those 180 days. Score is profit after costs averaged with the
   neighbouring settings. Needs 10 trades and a score above zero, or the coin is skipped that month.
3. **Entry**: the close moves outside the band (the previous close was not outside on that side). Trade towards the EMA at
   the next open; skip if the open is already past the target.
4. **Exit**: target is the EMA value of the signal candle, fixed. The stop does not move. No trend filter, no time limit.
5. **Size as tested**: 10 places, each 10% of the wallet, no leverage, one trade a coin.

**Backtest** (Delta, January 2025 to 18 December 2026, after costs): 434 trades, 70.7% won (about 72.7% needed), +0.36% a
trade (2025 +0.92%, 2026 -0.19%), wallet +13.1%, worst fall -22.9%, t 0.44 against 3.66, so it could be luck. 1 of 6 pass
marks met. Refitting on 90 days lost 0.41% a trade; on 365 days it made 1.69%, the best of six versions.

- [ ] Fix the open choices before any new test: refit window, share of coins, leverage
- [ ] Write the backtest class with unit tests, and match it to the research script
- [ ] Test it in one shared wallet with the live strategies, skipping coins they already use (Delta keeps one net position a
      coin). The backtest above did not skip them, so its results could change
- [ ] Write `check_signals` and the monthly refit. Keep managing an open trade, with its original target and stop, after its
      coin drops off the monthly list
- [ ] Paper trade with the rules unchanged
- [ ] Get the user's explicit OK before any live order

Research repo, next to this one: `../Research/mean_reversion_check.py` (`full()` and `best()`) and
`../Research/notes/2021-friedrichowski-mean-reversion.md`.

---

## 🔴 High Priority (Core Functionality)

### 1. WebSocket Client (`api/websocket_client.py`)

**Status**: Placeholder created  
**Priority**: HIGH  
**Estimated Effort**: 4-6 hours

**Tasks**:

- [ ] Implement WebSocket connection with authentication
- [ ] Add heartbeat mechanism for connection monitoring
- [ ] Implement automatic reconnection on disconnect
- [ ] Add channel subscription/unsubscription
- [ ] Support public channels: `v2_ticker`, `candlesticks`, `l2_orderbook`
- [ ] Support private channels: `positions`, `orders`, `user_trades`
- [ ] Add message parsing and callback handling
- [ ] Implement thread-safe message queue
- [ ] Add comprehensive error handling

**Files to Create/Modify**:

- `api/websocket_client.py` - Full implementation
- `tests/unit/test_websocket.py` - Unit tests

**Reference**: https://docs.delta.exchange/#websocket-feed

---

### 2. Data Storage (`data/storage.py`)

**Status**: Not started  
**Priority**: HIGH  
**Estimated Effort**: 3-4 hours

**Tasks**:

- [ ] Create SQLite database schema
  - [ ] Table: `candles` (timestamp, symbol, timeframe, OHLCV)
  - [ ] Table: `trades` (trade_id, timestamp, symbol, side, price, quantity, commission)
  - [ ] Table: `positions` (timestamp, symbol, size, entry_price, pnl)
  - [ ] Table: `orders` (order_id, timestamp, symbol, side, type, status, price, quantity)
- [ ] Implement CRUD operations with SQLAlchemy
- [ ] Add data compression for historical candles
- [ ] Implement CSV export functionality
- [ ] Add data validation before insertion
- [ ] Create indexes for fast queries

**Files to Create**:

- `data/storage.py` - Database operations
- `data/schema.py` - SQLAlchemy models
- `tests/unit/test_storage.py` - Unit tests

---

### 3. Data Fetcher (`data/fetcher.py`)

**Status**: Partially implemented in REST client  
**Priority**: MEDIUM  
**Estimated Effort**: 2-3 hours

**Tasks**:

- [ ] Create dedicated data fetcher class
- [ ] Implement caching to avoid redundant API calls
- [ ] Add data validation and cleaning
- [ ] Support bulk fetching for multiple symbols
- [ ] Implement incremental updates (fetch only new data)
- [ ] Add progress tracking for large fetches
- [ ] Integrate with storage layer

**Files to Create**:

- `data/fetcher.py` - Data fetching logic
- `tests/unit/test_fetcher.py` - Unit tests

**Integration**:

- Update `main.py` `cmd_fetch_data()` to use fetcher and save to database

---

### 4. Data Preprocessor (`data/preprocessor.py`)

**Status**: Not started  
**Priority**: MEDIUM  
**Estimated Effort**: 2-3 hours

**Tasks**:

- [ ] Implement data cleaning (handle missing values, outliers)
- [ ] Add timeframe resampling (e.g., 1h → 4h, 1d)
- [ ] Create tabular data formatter (pandas DataFrame)
- [ ] Add data normalization/standardization
- [ ] Implement rolling window calculations
- [ ] Add data quality checks

**Files to Create**:

- `data/preprocessor.py` - Data processing
- `tests/unit/test_preprocessor.py` - Unit tests

---

## 🟡 Medium Priority (Trading Features)

### 5. Strategy Framework (`strategies/`)

**Status**: Not started  
**Priority**: HIGH  
**Estimated Effort**: 6-8 hours

**Tasks**:

- [ ] Create base strategy class (`strategies/base.py`)
  - [ ] Abstract methods: `on_candle()`, `on_tick()`, `generate_signals()`
  - [ ] Strategy state management
  - [ ] Multi-timeframe support
  - [ ] Parameter configuration
- [ ] Implement technical indicators (`strategies/indicators.py`)
  - [ ] Moving Averages (SMA, EMA, WMA)
  - [ ] RSI (Relative Strength Index)
  - [ ] MACD (Moving Average Convergence Divergence)
  - [ ] Bollinger Bands
  - [ ] ATR (Average True Range)
  - [ ] Stochastic Oscillator
  - [ ] ADX (Average Directional Index)
- [ ] Create example strategies
  - [ ] `strategies/examples/moving_average.py` - MA crossover
  - [ ] `strategies/examples/rsi_strategy.py` - RSI overbought/oversold
  - [ ] `strategies/examples/mean_reversion.py` - Mean reversion

**Files to Create**:

- `strategies/base.py`
- `strategies/indicators.py`
- `strategies/examples/moving_average.py`
- `strategies/examples/rsi_strategy.py`
- `strategies/examples/mean_reversion.py`
- `tests/unit/test_strategies.py`

**Dependencies**: `ta` library (already installed)

---

### 6. Backtesting Engine (`backtesting/`)

**Status**: Not started  
**Priority**: HIGH  
**Estimated Effort**: 8-10 hours

**Tasks**:

- [ ] Create event-driven backtesting engine (`backtesting/engine.py`)
  - [ ] Event loop for processing candles
  - [ ] Order execution simulation
  - [ ] Slippage and commission modeling
  - [ ] Support for multiple strategies
- [ ] Implement portfolio management (`backtesting/portfolio.py`)
  - [ ] Position tracking
  - [ ] P&L calculation
  - [ ] Margin and leverage handling
  - [ ] Cash management
- [ ] Create performance metrics (`backtesting/metrics.py`)
  - [ ] Total return, annualized return
  - [ ] Sharpe ratio, Sortino ratio
  - [ ] Maximum drawdown, average drawdown
  - [ ] Win rate, profit factor
  - [ ] Trade statistics (avg win, avg loss, etc.)
- [ ] Build report generator (`backtesting/report.py`)
  - [ ] Trade-by-trade analysis
  - [ ] Equity curve generation
  - [ ] Performance summary

**Files to Create**:

- `backtesting/engine.py`
- `backtesting/portfolio.py`
- `backtesting/metrics.py`
- `backtesting/report.py`
- `backtesting/__init__.py`
- `tests/unit/test_backtesting.py`

**Integration**:

- Update `main.py` `cmd_backtest()` to run backtests

---

### 7. Live Trading Engine (`trading/`)

**Status**: Not started  
**Priority**: MEDIUM  
**Estimated Effort**: 10-12 hours

**Tasks**:

- [ ] Create live trading engine (`trading/live_engine.py`)
  - [ ] Real-time strategy execution
  - [ ] WebSocket data integration
  - [ ] Paper trading mode (simulated)
  - [ ] Live trading mode (real orders)
  - [ ] State persistence for recovery
- [ ] Implement order manager (`trading/order_manager.py`)
  - [ ] Order lifecycle management
  - [ ] Support order types: market, limit, stop-loss, stop-limit
  - [ ] Order status tracking
  - [ ] Partial fill handling
  - [ ] Order modification and cancellation
- [ ] Create position tracker (`trading/position_tracker.py`)
  - [ ] Real-time position monitoring
  - [ ] P&L tracking
  - [ ] Position reconciliation with exchange
- [ ] Build risk manager (`trading/risk_manager.py`)
  - [ ] Position size limits
  - [ ] Maximum drawdown protection
  - [ ] Daily loss limits
  - [ ] Exposure management
  - [ ] Emergency stop-loss

**Files to Create**:

- `trading/live_engine.py`
- `trading/order_manager.py`
- `trading/position_tracker.py`
- `trading/risk_manager.py`
- `trading/__init__.py`
- `tests/unit/test_trading.py`

**Integration**:

- Update `main.py` `cmd_live()` to start live trading

---

## 🟢 Low Priority (Enhancement Features)

### 8. Notifications (`notifications/`)

**Status**: Not started  
**Priority**: MEDIUM  
**Estimated Effort**: 3-4 hours

**Tasks**:

- [ ] Implement Discord notifications (`notifications/discord.py`)
  - [ ] Rich embeds with trade information
  - [ ] Alert levels (info, warning, error)
  - [ ] Rate limiting for notifications
  - [ ] Message templates
- [ ] Implement email notifications (`notifications/email.py`)
  - [ ] SMTP integration
  - [ ] HTML email templates
  - [ ] Attachment support (charts, reports)
  - [ ] Configurable recipients
- [ ] Create notification manager
  - [ ] Unified interface for all notification types
  - [ ] Notification queue
  - [ ] Retry logic for failed notifications

**Files to Create**:

- `notifications/discord.py`
- `notifications/email.py`
- `notifications/manager.py`
- `notifications/__init__.py`
- `tests/unit/test_notifications.py`

**Configuration**: Already set up in `.env` file

---

### 9. PDF Report Generation (`reporting/`)

**Status**: Not started  
**Priority**: LOW  
**Estimated Effort**: 6-8 hours

**Tasks**:

- [ ] Design PDF report layout
- [ ] Implement PDF generator (`reporting/pdf_generator.py`)
  - [ ] Executive summary section
  - [ ] Strategy parameters section
  - [ ] Performance metrics section
  - [ ] Trade history table
  - [ ] Chart embedding
- [ ] Create chart generator (`reporting/charts.py`)
  - [ ] Equity curve chart
  - [ ] Drawdown chart
  - [ ] Returns distribution histogram
  - [ ] Candlestick charts with indicators
  - [ ] Export to PNG/SVG
- [ ] Create report templates (`reporting/templates/`)

**Files to Create**:

- `reporting/pdf_generator.py`
- `reporting/charts.py`
- `reporting/templates/default.html`
- `reporting/__init__.py`
- `tests/unit/test_reporting.py`

**Dependencies**: ReportLab, matplotlib, plotly (already installed)

**Integration**:

- Update `main.py` `cmd_report()` to generate PDF reports

---

### 10. Terminal Interface (`terminal/`)

**Status**: Not started  
**Priority**: LOW  
**Estimated Effort**: 4-6 hours

**Tasks**:

- [ ] Enhance CLI (`terminal/cli.py`)
  - [ ] Better argument parsing
  - [ ] Interactive mode
  - [ ] Command history
  - [ ] Auto-completion
- [ ] Create terminal dashboard (`terminal/dashboard.py`)
  - [ ] Real-time data display using `rich`
  - [ ] Interactive tables
  - [ ] Live charts using `plotext`
  - [ ] Keyboard shortcuts
  - [ ] Status indicators

**Files to Create**:

- `terminal/cli.py`
- `terminal/dashboard.py`
- `terminal/__init__.py`
- `tests/unit/test_terminal.py`

**Dependencies**: rich, plotext (already installed)

---

### 11. GUI Interface (`gui/`)

**Status**: Not started  
**Priority**: LOW  
**Estimated Effort**: 15-20 hours

**Tasks**:

- [ ] Create main window (`gui/main_window.py`)
  - [ ] Menu bar (File, View, Tools, Help)
  - [ ] Tab-based interface
  - [ ] Dashboard tab
  - [ ] Backtesting tab
  - [ ] Live trading tab
  - [ ] Data management tab
  - [ ] Settings tab
- [ ] Build reusable components (`gui/components/`)
  - [ ] Candlestick charts (`charts.py`)
  - [ ] Data tables (`tables.py`)
  - [ ] Custom controls (`controls.py`)
- [ ] Create themes (`gui/themes.py`)
  - [ ] Dark theme
  - [ ] Light theme
  - [ ] Custom color schemes

**Files to Create**:

- `gui/main_window.py`
- `gui/components/charts.py`
- `gui/components/tables.py`
- `gui/components/controls.py`
- `gui/themes.py`
- `gui/__init__.py`

**Dependencies**: dearpygui (already installed)

**Integration**:

- Update `main.py` `cmd_gui()` to launch GUI

---

## 🔵 Testing & Documentation

### 12. Comprehensive Testing

**Status**: Not started  
**Priority**: MEDIUM  
**Estimated Effort**: 8-10 hours

**Tasks**:

- [ ] Unit tests for all modules
  - [ ] Core (config, logger, exceptions)
  - [ ] API (rest_client, websocket_client, rate_limiter)
  - [ ] Data (models, storage, fetcher, preprocessor)
  - [ ] Strategies
  - [ ] Backtesting
  - [ ] Trading
  - [ ] Notifications
  - [ ] Reporting
- [ ] Integration tests
  - [ ] API integration with Delta Exchange testnet
  - [ ] Database operations
  - [ ] End-to-end backtesting
  - [ ] End-to-end live trading (paper mode)
- [ ] Performance tests
  - [ ] Large dataset handling
  - [ ] Concurrent operations
  - [ ] Memory usage

**Target Coverage**: >80%

---

### 13. Documentation

**Status**: README created  
**Priority**: LOW  
**Estimated Effort**: 4-6 hours

**Tasks**:

- [ ] API documentation (docstrings → Sphinx)
- [ ] User guide
  - [ ] Installation guide
  - [ ] Configuration guide
  - [ ] Strategy development guide
  - [ ] Backtesting guide
  - [ ] Live trading guide
- [ ] Developer guide
  - [ ] Architecture overview
  - [ ] Contributing guidelines
  - [ ] Code style guide
- [ ] Examples and tutorials
  - [ ] Basic usage examples
  - [ ] Strategy examples
  - [ ] Advanced topics

---

## 📋 Summary

### Completed ✅

- Core infrastructure (config, logging, exceptions)
- REST API client with rate limiting
- Data models with Pydantic validation
- Historical data fetching (30 days default)
- Project structure and setup
- README and quick start guide

### In Progress 🚧

- None currently

### Not Started ⏳

- WebSocket client (HIGH)
- Data storage (HIGH)
- Data fetcher (MEDIUM)
- Data preprocessor (MEDIUM)
- Strategy framework (HIGH)
- Backtesting engine (HIGH)
- Live trading engine (MEDIUM)
- Notifications (MEDIUM)
- PDF reporting (LOW)
- Terminal interface (LOW)
- GUI interface (LOW)
- Comprehensive testing (MEDIUM)
- Full documentation (LOW)

---

## 🎯 Recommended Implementation Order

1. **Phase 1: Data Infrastructure** (1-2 weeks)

   - Data storage
   - Data fetcher
   - Data preprocessor

2. **Phase 2: Strategy & Backtesting** (2-3 weeks)

   - Strategy framework
   - Technical indicators
   - Backtesting engine
   - Performance metrics

3. **Phase 3: Live Trading** (2-3 weeks)

   - WebSocket client
   - Live trading engine
   - Order manager
   - Risk manager
   - Paper trading mode

4. **Phase 4: Notifications & Reporting** (1-2 weeks)

   - Discord notifications
   - Email notifications
   - PDF report generation
   - Charts

5. **Phase 5: User Interfaces** (2-3 weeks)

   - Terminal dashboard
   - GUI interface

6. **Phase 6: Testing & Documentation** (1-2 weeks)
   - Comprehensive testing
   - Documentation
   - Examples

**Total Estimated Time**: 9-15 weeks (part-time development)

---

## 🔗 Quick Links

- [Implementation Plan](implementation_plan.md)
- [Walkthrough](walkthrough.md)
- [README](../README.md)
- [Delta Exchange API Docs](https://docs.delta.exchange/)

---

**Last Updated**: 2025-11-30  
**Project Version**: 0.1.0  
**Status**: Foundation Complete, Ready for Extension
