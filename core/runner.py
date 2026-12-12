"""Strategy Runner Module."""

import time
import math
import threading
import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
from typing import Optional, List, Dict, Any

import pandas as pd

from core.logger import get_logger, HumanReadableFormatter
from core.config import Config
from notifications.manager import NotificationManager
from api.rest_client import DeltaRestClient
from core.trading import execute_strategy_signal, get_trade_config
from core.candle_aggregator import aggregate_candles_to_3h

logger = get_logger(__name__)

def run_strategy_terminal(
    config: Config,
    strategy_name: str,
    symbol: str,
    mode: str,
    candle_type: str = "heikin-ashi",
    timeframe: str = "1h",
    shared_client: Optional["DeltaRestClient"] = None,
    shared_notifier: Optional["NotificationManager"] = None,
    log_file: Optional[str] = None,
    prefetched_wallet_balance_str: Optional[str] = None,
    cycle_lock: Optional[threading.Lock] = None,
    symbol_settings: Optional[Dict[str, Any]] = None,
):
    """
    Run strategy in terminal mode with dashboard output.
    
    Args:
        config: Application configuration
        strategy_name: Name of strategy to run
        symbol: Trading symbol
        mode: 'live' or 'paper'
        candle_type: 'heikin-ashi' or 'standard'
        timeframe: Candle timeframe (e.g., '1h', '3h', '4h')
        shared_client: Optional pre-created DeltaRestClient to share across threads.
                       When provided, its internal RateLimiter (with threading.Lock)
                       automatically serializes API calls across all coin threads.
        shared_notifier: Optional pre-created NotificationManager to share.
        log_file: Optional per-symbol log file path (used in multi-coin mode).
                  When set, a dedicated RotatingFileHandler is added just for this
                  symbol's thread so its logs go to a separate file.
        prefetched_wallet_balance_str: Optional pre-fetched wallet balance string.
                  In multi-coin mode this is fetched ONCE by run_multi_symbol_terminal()
                  and passed to all symbol threads to avoid redundant API calls.
                  When None the balance is fetched normally (single-coin mode).
        cycle_lock: Optional shared threading.Lock passed from run_multi_symbol_terminal().
                  Each thread acquires this lock at the START of its API work phase
                  (candle fetch + signal check + position fetch) and releases it just
                  before sleeping. This ensures only ONE symbol runs its API-heavy
                  cycle at a time, preventing concurrent bursts that exhaust the
                  150 req/5min rate limit. None = no locking (single-coin mode).
        symbol_settings: Optional dictionary of settings specific to this symbol,
                         passed from run_multi_symbol_terminal().
    """
    # --- Per-symbol log file setup (multi-coin mode) ---
    # Add a dedicated RotatingFileHandler for this symbol so its log records
    # are written to their own file regardless of what other threads are doing.
    # A ThreadFilter is applied so only records originating from this thread
    # reach this file handler, keeping the per-coin files clean and separate.
    if log_file:
        _add_per_symbol_log_handler(
            symbol=symbol,
            log_file=log_file,
            log_max_bytes=config.log_max_bytes,
            log_backup_count=config.log_backup_count,
        )

    # Use shared client/notifier if provided (multi-coin mode), otherwise create
    # independent instances (single-coin mode, backward compatible).
    client = shared_client if shared_client is not None else DeltaRestClient(config)
    notifier = shared_notifier if shared_notifier is not None else NotificationManager(config)
    
    # Resolve Product & Precision
    # Fetch products ONCE at startup and cache the product_id for this symbol.
    # This avoids repeated get_products() calls inside the main loop (which burned
    # ~10 extra API requests per 10-min cycle across 5 symbol-threads, exhausting
    # the 150 req/5min rate limit).
    logger.info(f"Resolving product details for {symbol}...")
    try:
        products_init = client.get_products()
        target_prod_init = next((p for p in products_init if p.get('symbol') == symbol), None)
    except Exception as e:
        logger.warning(f"Failed to fetch initial products: {e}")
        target_prod_init = None

    # Cache product_id so reconciliation and dashboard can reuse it without
    # calling get_products() on every loop iteration.
    cached_product_id: Optional[int] = target_prod_init.get('id') if target_prod_init else None
    logger.info(f"Cached product_id={cached_product_id} for {symbol}")

    p_decimals = 2 # Default
    if target_prod_init and 'tick_size' in target_prod_init:
        try:
             ts = float(target_prod_init['tick_size'])
             if ts < 1 and ts > 0:
                 p_decimals = math.ceil(abs(math.log10(ts)))
             elif ts >= 1:
                 p_decimals = 0 # No decimals for large ticks
             # E.g. 0.1 -> 1, 0.01 -> 2, 0.0001 -> 4
        except Exception as e:
             logger.warning(f"Error calculating precision: {e}")
    
    logger.info(f"Using {p_decimals} decimal places for {symbol} (Tick Size: {target_prod_init.get('tick_size') if target_prod_init else '?'})")
    
    # Initialize Strategy
    # Ideally we'd use a strategy factory, but for now we hardcode BTCUSD Double Dip
    if strategy_name.lower() in ["btcusd", "double-dip", "doubledip"]:
        from strategies.double_dip_rsi import DoubleDipRSIStrategy
        strategy = DoubleDipRSIStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized DoubleDipRSIStrategy for {symbol}")
    elif strategy_name.lower() in ["cci-ema", "cciema"]:
        from strategies.cci_ema_strategy import CCIEMAStrategy
        strategy = CCIEMAStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized CCIEMAStrategy for {symbol}")
    elif strategy_name.lower() in ["rs-50-ema", "rsi-50-ema", "rsi50ema"]:
        from strategies.rsi_50_ema_strategy import RSI50EMAStrategy
        strategy = RSI50EMAStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized RSI50EMAStrategy for {symbol}")
    elif strategy_name.lower() in ["macd-psar-100ema", "macd_psar_100ema", "macdpsar"]:
        from strategies.macd_psar_100ema_strategy import MACDPSAR100EMAStrategy
        strategy = MACDPSAR100EMAStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized MACDPSAR100EMAStrategy for {symbol}")
    elif strategy_name.lower() in ["rsi-200-ema", "rsi_200_ema", "rsi200ema"]:
        from strategies.rsi_200_ema_strategy import RSI200EMAStrategy
        strategy = RSI200EMAStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized RSI200EMAStrategy for {symbol}")
    elif strategy_name.lower() in ["rsi-supertrend", "rsi_supertrend", "rsisupertrend"]:
        from strategies.rsi_supertrend_strategy import RSISupertrendStrategy
        strategy = RSISupertrendStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized RSISupertrendStrategy for {symbol}")
    elif strategy_name.lower() in ["donchian-channel", "donchian_channel", "donchianchannel"]:
        from strategies.donchian_strategy import DonchianChannelStrategy
        strategy = DonchianChannelStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized DonchianChannelStrategy for {symbol}")
    elif strategy_name.lower() in ["ema-cross", "ema_cross", "emacross"]:
        from strategies.ema_cross_strategy import EMACrossStrategy
        strategy = EMACrossStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized EMACrossStrategy for {symbol}")
    elif strategy_name.lower() in ["bb-breakout", "bb_breakout", "bbbreakout"]:
        from strategies.bb_breakout_strategy import BBBreakoutStrategy
        strategy = BBBreakoutStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized BBBreakoutStrategy for {symbol}")
    elif strategy_name.lower() in ["ema-channel", "ema_channel", "emachannel"]:
        from strategies.ema_channel_strategy import EMAChannelStrategy
        strategy = EMAChannelStrategy(symbol=symbol)
        strategy.timeframe = timeframe
        logger.info(f"Initialized EMAChannelStrategy for {symbol}")
    else:
        logger.error(f"Unknown strategy name: {strategy_name}")
        return

    # Update strategy-specific parameters that depend on timeframe
    if hasattr(strategy, '_update_bars_per_day'):
        strategy._update_bars_per_day(timeframe)
    else:
        logger.error(f"Unknown strategy: {strategy_name}")
        return

    # Wait for Internet Connectivity (RPi Startup Fix)
    logger.info("Waiting for network connectivity...")
    network_retries = 0
    while network_retries < 30:
        try:
            import socket
            sock = socket.create_connection(("8.8.8.8", 53), timeout=3)
            sock.close()
            logger.info("Network connected.")
            break
        except OSError:
            network_retries += 1
            if network_retries % 5 == 0:
                logger.warning(f"Waiting for network... ({network_retries}/30)")
            time.sleep(2)
    else:
        logger.error("Network connection timed out after 60s. Proceeding anyway.")

    # Get System Hostname
    import socket
    hostname = socket.gethostname()

    logger.info("Starting strategy loop... Press Ctrl+C to stop.")
    
    # Get Trade Configuration for startup alert
    trade_config = get_trade_config(symbol, sizing_config=symbol_settings)
    enabled_str = "ENABLED" if trade_config['enabled'] else "DISABLED"

    # Pass leverage to strategy so milestone % is interpreted as margin PnL %
    if hasattr(strategy, 'leverage'):
        strategy.leverage = trade_config['leverage']
    
    # ANSI color codes for Discord
    # \u001b[0;32m = Green, \u001b[0;31m = Red, \u001b[0m = Reset
    ansi_enabled_str = f"\u001b[0;32m{enabled_str}\u001b[0m" if trade_config['enabled'] else f"\u001b[0;31m{enabled_str}\u001b[0m"
    
    # Wallet balance for startup message.
    # In multi-coin mode this is passed in pre-fetched (fetched ONCE in
    # run_multi_symbol_terminal) to avoid 5 redundant API calls at startup.
    # In single-coin mode we fetch it here as usual.
    if prefetched_wallet_balance_str is not None:
        wallet_balance_str = prefetched_wallet_balance_str
        logger.info(f"Using pre-fetched wallet balance: {wallet_balance_str}")
    else:
        wallet_balance_str = "N/A"
        try:
            logger.info("Fetching wallet balance for startup message...")
            wallet_data = client.get_wallet_balance()
            
            # Get the collateral currency
            # Delta Exchange uses 'USD' as the symbol (not USDT)
            collateral_currency = "USD"
            
            balance_obj = {}
            if isinstance(wallet_data, list):
                # Log all available assets
                available_assets = [b.get('asset_symbol', 'unknown') for b in wallet_data]
                logger.info(f"Available assets in wallet (list): {available_assets}")
                balance_obj = next((b for b in wallet_data if b.get('asset_symbol') == collateral_currency), {})
            elif isinstance(wallet_data, dict):
                data_source = wallet_data.get('result', wallet_data)
                if isinstance(data_source, list):
                    # Log all available assets
                    available_assets = [b.get('asset_symbol', 'unknown') for b in data_source]
                    logger.info(f"Available assets in wallet (dict->list): {available_assets}")
                    balance_obj = next((b for b in data_source if b.get('asset_symbol') == collateral_currency), {})
                elif isinstance(data_source, dict):
                    # Log all keys in the dict
                    logger.info(f"Wallet data keys: {list(data_source.keys())}")
                    if data_source.get('asset_symbol') == collateral_currency:
                        balance_obj = data_source
                    else:
                        balance_obj = data_source.get(collateral_currency, {})
            
            if balance_obj:
                available_balance = float(balance_obj.get('available_balance', 0.0))
                wallet_balance_str = f"${available_balance:,.2f}"
                logger.info(f"Startup wallet balance: {wallet_balance_str}")
            else:
                # Try fallback to USDT if USD not found
                collateral_currency_fallback = "USDT"
                if isinstance(wallet_data, dict):
                    data_source = wallet_data.get('result', wallet_data)
                    if isinstance(data_source, list):
                        balance_obj = next((b for b in data_source if b.get('asset_symbol') == collateral_currency_fallback), {})
                        if balance_obj:
                            available_balance = float(balance_obj.get('available_balance', 0.0))
                            wallet_balance_str = f"${available_balance:,.2f}"
                            logger.info(f"Startup wallet balance ({collateral_currency_fallback}): {wallet_balance_str}")
                
                if not balance_obj:
                    logger.warning(f"Could not find {collateral_currency} or {collateral_currency_fallback} balance in wallet data")
                    # Try to find ANY balance as fallback
                if isinstance(wallet_data, dict):
                    data_source = wallet_data.get('result', wallet_data)
                    if isinstance(data_source, list) and len(data_source) > 0:
                        # Use first available balance
                        first_balance = data_source[0]
                        asset_sym = first_balance.get('asset_symbol', 'Unknown')
                        available_balance = float(first_balance.get('available_balance', 0.0))
                        wallet_balance_str = f"${available_balance:,.2f} ({asset_sym})"
                        logger.info(f"Using first available balance: {wallet_balance_str}")
        except Exception as e:
            logger.warning(f"Failed to fetch wallet balance for startup: {e}")
    
    mode_color = "1;32" if mode.lower() == "live" else "1;36"
    start_msg = (
        f"{symbol} {strategy_name} started on host: {hostname}\n"
        f"Mode: \u001b[{mode_color}m{mode.upper()}\u001b[0m\n"
        f"Timeframe: {timeframe}\n"
        f"Candle Type: {candle_type}\n"
        f"Order Placement: {ansi_enabled_str}\n"
        f"Order Size: {trade_config['order_size']}\n"
        f"Leverage: {trade_config['leverage']}x\n"
        # Target Margin is the configured capital allocation per trade (from TARGET_MARGIN_{ASSET} in .env)
        f"Target Margin: \u001b[0;35m${trade_config['target_margin']:,.2f}\u001b[0m\n"
        f"Wallet Balance: \u001b[0;36m{wallet_balance_str}\u001b[0m"
    )
    
    notifier.send_status_message(
        f"Strategy Started (Terminal - {mode})", 
        start_msg,
        order_placement_enabled=trade_config['enabled']
    )
    
    try:
        while True:
            try:
                # Acquire the cycle lock before any API work.
                # In multi-coin mode, this ensures only ONE symbol thread runs its
                # API-intensive phase at a time (candle fetch + signal check +
                # position fetch). Other threads block here until the lock is released
                # just before sleeping. Single-coin mode: cycle_lock is None (no-op).
                if cycle_lock is not None:
                    logger.info(f"[{symbol}] Waiting for cycle lock...")
                    cycle_lock.acquire()
                    logger.info(f"[{symbol}] Cycle lock acquired. Starting API work.")

                try:
                    # Initialize live_pos_data to prevent UnboundLocalError in reconciliation
                    live_pos_data = None
                    
                    # 1. Fetch Data (1h candles for aggregation to 3h)
                    # Check for strategy-specific historical days, otherwise use default
                    strategy_config = config.settings.get("strategies", {}).get(strategy_name.replace("-", "_").replace("rsi_200_ema", "rsi_200_ema"), {})
                    days_lookback = strategy_config.get("historical_days", getattr(config, 'default_historical_days', 30))

                    end_time = int(time.time())
                    start_time = end_time - (days_lookback * 24 * 3600)
                    
                    logger.info(f"Fetching {days_lookback} days of historical data for {strategy_name}")
                    
                    # Fetch history using the paginated get_historical_candles method.
                    # The Delta Exchange API caps responses at ~2000 candles per request,
                    # so for large lookbacks (e.g. 180 days = ~4320 1H candles) we need
                    # automatic pagination to retrieve the full dataset.
                    # For 3h candles (180m), we fetch 1h and aggregate afterwards.
                    fetch_resolution = "1h" if timeframe == "180m" else timeframe
                    
                    candles = client.get_historical_candles(
                        symbol=symbol,
                        resolution=fetch_resolution,
                        start=start_time,
                        end=end_time,
                    )
                    
                    if not candles:
                        logger.warning(f"No candle data fetched for {symbol}")
                        time.sleep(10)
                        continue
                    
                    # Aggregate 1h to 3h if needed
                    if timeframe == "180m":
                        logger.info(f"Aggregating {len(candles)} 1h candles to 3h...")
                        candles = aggregate_candles_to_3h(candles)
                        logger.info(f"Aggregation complete: {len(candles)} 3h candles")
                    
                    # Parse
                    df = pd.DataFrame(candles)
                    if 'close' in df.columns and 'time' in df.columns:
                     # Ensure correct sort order (ascending time)
                     # Check first and last time
                     first_time = df['time'].iloc[0]
                     last_time = df['time'].iloc[-1]
                     
                     # If descending (newest first), reverse it
                     if first_time > last_time:
                         df = df.iloc[::-1].reset_index(drop=True)
                     
                     # Capture authentic Market Price (LTP) before any conversion
                     market_price = float(df['close'].iloc[-1])

                     # Determine Candle Type
                     use_ha = (candle_type.lower() == "heikin-ashi")
                     
                     if use_ha:
                         logger.info(f"Calculating Heikin Ashi for {len(df)} candles...")
                         # Full Heikin Ashi Transformation
                         # HA_Close = (O + H + L + C) / 4
                         # HA_Open = (Prev_HA_Open + Prev_HA_Close) / 2
                         # HA_High = Max(H, HA_Open, HA_Close)
                         # HA_Low = Min(L, HA_Open, HA_Close)
                         
                         df_ha = df.copy()
                         
                         # Ensure float types
                         o = df['open'].astype(float)
                         h = df['high'].astype(float)
                         l = df['low'].astype(float)
                         c = df['close'].astype(float)
                         
                         # Preserve raw close for trailing stop / market-price checks
                         df_ha['raw_close'] = c.values
                         
                         # 1. HA Close
                         df_ha['close'] = (o + h + l + c) / 4.0
                         
                         # 2. HA Open (Iterative calculation required)
                         ha_open_list = [0.0] * len(df)
                         ha_close_list = df_ha['close'].values
                         
                         # First candle: HA_Open = (Open + Close) / 2
                         ha_open_list[0] = (o.iloc[0] + c.iloc[0]) / 2.0
                         
                         for i in range(1, len(df)):
                             # HA_Open[i] = (HA_Open[i-1] + HA_Close[i-1]) / 2
                             ha_open_list[i] = (ha_open_list[i-1] + ha_close_list[i-1]) / 2.0
                             
                         df_ha['open'] = ha_open_list
                         
                         # 3. HA High / Low
                         df_ha['high'] = df_ha[['high', 'open', 'close']].max(axis=1)
                         df_ha['low'] = df_ha[['low', 'open', 'close']].min(axis=1)
                         
                         # Replace original df with HA df for strategy use
                         df = df_ha
                         closes = df['close']
                         logger.info("Heikin Ashi calculation complete.")
                     else:
                         closes = df['close'].astype(float)

                     # 2. Run Backtest / Warmup
                     # Always run to populate strategy.trades for the dashboard.
                     # If live state was already restored from disk, snapshot the key
                     # position fields beforehand and re-apply them afterwards so the
                     # open trade is not clobbered by the backtest loop.
                     #
                     # IMPORTANT: run_backtest() resets all in-memory state on every
                     # cycle, so we must check the disk state file NOW (before the
                     # backtest runs) to correctly detect an active paper/live trade.
                     # Without this, paper mode always loses the position after the
                     # first 10-min cycle because the in-memory state was wiped.
                     from core.persistence import load_strategy_state as _load_state
                     _disk_state = _load_state(symbol, strategy_name.replace("-", "_").replace("ema-channel", "ema_channel").replace("donchian-channel", "donchian_channel"))
                     _disk_position = (_disk_state or {}).get('current_position', 0)
                     has_restored_live_state = (
                         getattr(strategy, 'current_position', 0) != 0
                         or getattr(strategy, 'entry_price', None) is not None
                         or getattr(strategy, 'restored_from_disk', False)
                         or _disk_position != 0  # Active trade persisted to disk
                     )
                     if len(df) > 1:
                         if has_restored_live_state:
                             # Snapshot live position state before backtest overwrites it
                             _snap_position      = getattr(strategy, 'current_position',    0)
                             _snap_entry_price   = getattr(strategy, 'entry_price',         None)
                             _snap_active_trade  = getattr(strategy, 'active_trade',        None)
                             _snap_tp            = getattr(strategy, 'tp_level',            None)
                             _snap_trail         = getattr(strategy, 'trailing_stop_level', None)
                             _snap_initial_sl    = getattr(strategy, 'initial_sl_price',    None)
                             _snap_partial_done  = getattr(strategy, 'partial_exit_done',   False)
                             _snap_trade_id      = getattr(strategy, 'trade_id',            None)
                             # Snapshot milestone_hit so backtest's reset_milestones() doesn't wipe it
                             _snap_milestone_hit = getattr(strategy, 'milestone_hit', False)
                             logger.info("Running backtest warmup for trade history (live state will be restored after)...")
                         else:
                             logger.info("Backtesting history for warmup...")

                         strategy.run_backtest(df.iloc[:-1])
                         logger.info("Backtest warmup complete.")

                         if has_restored_live_state:
                             # Re-apply the live position on top of the backtest trade list.
                             # For paper mode: if in-memory snap is FLAT (was wiped) but disk
                             # has an active position, restore it from the disk state directly.
                             if _snap_position == 0 and _disk_position != 0 and _disk_state:
                                 logger.info(
                                     f"[{symbol}] In-memory state was FLAT but disk shows active position "
                                     f"({_disk_position}). Restoring from disk state for paper trade continuity."
                                 )
                                 strategy.load_state()
                                 if hasattr(strategy, '_load_from_disk'):
                                     strategy._load_from_disk()
                                 strategy.restored_from_disk = True
                             else:
                                 strategy.current_position    = _snap_position
                                 strategy.entry_price         = _snap_entry_price
                                 strategy.active_trade        = _snap_active_trade
                                 if hasattr(strategy, 'tp_level'):
                                     strategy.tp_level            = _snap_tp
                                 if hasattr(strategy, 'trailing_stop_level'):
                                     strategy.trailing_stop_level = _snap_trail
                                 if hasattr(strategy, 'initial_sl_price'):
                                     strategy.initial_sl_price    = _snap_initial_sl
                                 if hasattr(strategy, 'partial_exit_done'):
                                     strategy.partial_exit_done   = _snap_partial_done
                                 strategy.trade_id            = _snap_trade_id
                                 # Restore milestone_hit — run_backtest() calls reset_milestones()
                                 # which wipes in-memory state. Re-apply the pre-backtest snapshot
                                 # so an already-hit milestone doesn't re-fire after every cycle.
                                 if hasattr(strategy, 'milestone_hit'):
                                     strategy.milestone_hit = _snap_milestone_hit
                                     logger.info(f"[{symbol}] Restored milestone_hit from pre-backtest snapshot: {_snap_milestone_hit}")
                             logger.info("Live position state restored on top of backtest history.")
                         else:
                             # No live state was on disk — the bot was flat before this restart.
                             # The backtest may have ended mid-trade (last historical signal was
                             # an open LONG/SHORT). Reset position to FLAT so that stale backtest
                             # state does NOT leak into live reconciliation and trigger a false
                             # EXIT signal every restart cycle.
                             if strategy.current_position != 0:
                                 logger.info(
                                     f"[{symbol}] Backtest ended with open position "
                                     f"({strategy.current_position}) but no live state on disk. "
                                     f"Resetting to FLAT for live reconciliation."
                                 )
                             strategy.current_position    = 0
                             strategy.entry_price         = None
                             strategy.active_trade        = None
                             if hasattr(strategy, 'tp_level'):
                                 strategy.tp_level            = None
                             if hasattr(strategy, 'trailing_stop_level'):
                                 strategy.trailing_stop_level = None
                             if hasattr(strategy, 'initial_sl_price'):
                                 strategy.initial_sl_price    = None
                             if hasattr(strategy, 'partial_exit_done'):
                                 strategy.partial_exit_done   = False
                             strategy.trade_id            = None
                         logger.info("Warmup complete. Position reconciliation will happen in the main loop.")

                     retry_signal = None  # (action, reason) of a failed exit to re-send this cycle

                     try:
                         # 3. CONSOLIDATED RECONCILIATION & POSITION FETCH
                         # Fetch live position data for signal check, dashboard, and reconciliation.
                         # This happens EVERY cycle now.
                         live_pos_data = None
                         if cached_product_id is not None:
                             pid = cached_product_id
                             # Use get_positions (plural) which hits /v2/positions/margined
                             all_positions = client.get_positions(product_id=pid)
                             
                             if isinstance(all_positions, dict):
                                  all_positions = [all_positions]
                                  
                             for p in all_positions:
                                 if isinstance(p, dict):
                                      p_id = p.get('product_id')
                                      if p_id and str(p_id) == str(pid):
                                          live_pos_data = p
                                          break
                                      if len(all_positions) == 1:
                                          live_pos_data = p
                                          break

                             # Transient API Sync Lag Mitigation:
                             # If the strategy in memory believes it has an active position (strategy.current_position != 0),
                             # but the API returned flat (live_pos_data is None or size == 0.0),
                             # sleep for 2 seconds and retry the position fetch once to avoid false flat reconciliations.
                             # NOTE: In PAPER mode, the exchange ALWAYS returns FLAT (no real orders placed),
                             # so we skip this retry entirely — it is meaningless for paper trades.
                             strategy_pos = getattr(strategy, 'current_position', 0)
                             api_size = float(live_pos_data.get('size', 0.0)) if live_pos_data else 0.0
                             if strategy_pos != 0 and api_size == 0.0 and mode.lower() != "paper":
                                 logger.warning(
                                     f"[{symbol}] API returned FLAT position, but strategy memory is in an active position ({strategy_pos}). "
                                     f"Retrying position fetch in 2 seconds to mitigate transient API lag..."
                                 )
                                 time.sleep(2)
                                 all_positions = client.get_positions(product_id=pid)
                                 if isinstance(all_positions, dict):
                                     all_positions = [all_positions]
                                 
                                 live_pos_data = None
                                 for p in all_positions:
                                     if isinstance(p, dict):
                                          p_id = p.get('product_id')
                                          if p_id and str(p_id) == str(pid):
                                              live_pos_data = p
                                              break
                                          if len(all_positions) == 1:
                                              live_pos_data = p
                                              break
                         
                         size = 0.0
                         entry_price = 0.0
                         if live_pos_data:
                             size = float(live_pos_data.get('size', 0.0))
                             entry_price = float(live_pos_data.get('entry_price', 0.0))
                             logger.info(f"Cycle Position: {symbol} Size={size}, Price={entry_price}")
                         else:
                             logger.info(f"Cycle Position: {symbol} FLAT")

                         # Trigger Reconciliation EVERY cycle.
                         # This ensures bot state recovers if exchange position changes externally.
                         current_market_price = float(closes.iloc[-1]) if not closes.empty else 0.0
                         recon_action, recon_reason = (None, "")
                         
                         # Capture existing trade_id BEFORE reconciliation might clear it
                         existing_trade_id = getattr(strategy, 'trade_id', None)
                         
                         # PAPER MODE GUARD: In paper mode the exchange always returns FLAT
                         # (size == 0) because no real orders are placed. Calling
                         # reconcile_position() in this state causes strategies to run
                         # their "exchange is flat but strategy thinks it's long/short"
                         # cleanup path, which deletes the disk state file via
                         # clear_strategy_state(). Once the file is gone the next cycle
                         # (or any restart) cannot detect the open paper trade and fires
                         # a duplicate entry. Skip reconciliation entirely for paper
                         # mode when the exchange reports flat — signal-based exits from
                         # check_signals() still fire normally.
                         if mode.lower() == "paper" and size == 0.0:
                             logger.info(
                                 f"[{symbol}] [PAPER] Skipping reconcile_position — "
                                 f"exchange always FLAT in paper mode (no real orders). "
                                 f"Paper trade state preserved on disk."
                             )
                         else:
                             try:
                                 # Try matching Rule 3 signature first
                                 recon_action, recon_reason = strategy.reconcile_position(size, entry_price, current_market_price, live_pos_data=live_pos_data)
                             except TypeError:
                                 try:
                                     recon_action, recon_reason = strategy.reconcile_position(size, entry_price, current_market_price)
                                 except TypeError:
                                     recon_action, recon_reason = strategy.reconcile_position(size, entry_price)

                         # -------------------------------------------------------
                         # PENDING EXIT RETRY
                         # If a previous cycle's EXIT order failed (e.g. API timeout)
                         # and the exchange position is still open, re-send the failed
                         # action through the normal signal path below (a real order,
                         # not a reconciliation journal entry) so we retry in the very
                         # next cycle rather than waiting up to 1h for the signal to
                         # re-trigger naturally. That path also updates the strategy
                         # state on success and stores the action again on failure.
                         # -------------------------------------------------------
                         pending_exit_action = getattr(strategy, 'pending_exit_action', None)
                         if pending_exit_action and not recon_action and live_pos_data:
                             pending_size = float(live_pos_data.get('size', 0))
                             if pending_size != 0:
                                 retry_signal = (
                                     pending_exit_action,
                                     f"[RETRY] Previous {pending_exit_action} order failed "
                                     f"(API timeout) — retrying position close.",
                                 )
                                 logger.warning(
                                     f"[{symbol}] Retrying failed exit from previous cycle: "
                                     f"{pending_exit_action} (exchange position still open: {pending_size})"
                                 )
                                 # Cleared here; a failed retry stores it again, so the close is
                                 # retried every cycle while the exchange position stays open.
                                 strategy.pending_exit_action = None
                             else:
                                 # Position already flat — original order must have landed silently
                                 logger.info(
                                     f"[{symbol}] pending_exit_action={pending_exit_action} cleared: "
                                     f"exchange position is already flat."
                                 )
                                 strategy.pending_exit_action = None

                         # In PAPER mode, the exchange always returns FLAT (no real orders placed).
                         # A reconciliation EXIT triggered by "exchange is FLAT" is always a false
                         # positive in paper mode — suppress it so the paper trade is not closed
                         # every 10 minutes. Real signal-based exits from check_signals() still fire.
                         if recon_action and mode.lower() == "paper" and size == 0.0:
                             logger.info(
                                 f"[{symbol}] [PAPER] Suppressing reconciliation {recon_action} — "
                                 f"exchange returns FLAT in paper mode (expected). "
                                 f"Paper trade remains open."
                             )
                             recon_action = None
                             recon_reason = ""

                         # If reconciliation triggered an exit (e.g. SL hit on exchange), journal it immediately
                         if recon_action:
                             logger.info(f"[{symbol}] Reconciliation action detected: {recon_action} - {recon_reason}")
                             
                             execute_strategy_signal(
                                 client=client,
                                 notifier=notifier,
                                 symbol=symbol,
                                 action=recon_action,
                                 price=current_market_price,
                                 market_price=market_price,
                                 rsi=getattr(strategy, 'last_rsi', None) or getattr(strategy, 'last_cci', None),
                                 reason=recon_reason,
                                 mode=mode,
                                 strategy_name=strategy_name,
                                 enable_partial_tp=getattr(strategy, 'enable_partial_tp', False),
                                 timeframe=timeframe,
                                 atr=getattr(strategy, 'last_atr', None),
                                 sizing_config=symbol_settings,
                                 stop_loss_price=getattr(strategy, 'initial_sl_price', None),
                                 stop_loss_pct=getattr(strategy, 'stop_loss_pct', None),
                                 is_reconciliation=True,
                                 trade_id=existing_trade_id,
                                 product=target_prod_init,
                                 strategy_current_position=getattr(strategy, 'current_position', 0),
                                 entry_price=getattr(strategy, 'entry_price', None),
                                 max_price_seen=getattr(strategy, 'max_price_seen', None),
                                 min_price_seen=getattr(strategy, 'min_price_seen', None)
                             )
                     except Exception as e:
                          logger.error(f"[{symbol}] Critical error in reconciliation: {e}", exc_info=True)
                          notifier.send_error(f"Reconciliation Error [{symbol}]", f"Failed to reconcile position: {e}\n\nPlease check the logs for details.")

                     # Now process current live candle
                     current_time_ms = int(time.time() * 1000)
                     price = float(closes.iloc[-1])

                     if hasattr(strategy, 'calculate_indicators'):
                         # Run signal check for the current candle.
                         # Pass live_pos_data as keyword argument
                         # Attempt to pass live_pos_data if strategy supports it
                         try:
                             action, reason = strategy.check_signals(df, current_time_ms, live_pos_data=live_pos_data)
                              
                             # Update MFE/MAE excursions every cycle while in a trade
                             if hasattr(strategy, 'update_excursions'):
                                  # Use the authentic market price (closes.iloc[-1])
                                  strategy.update_excursions(float(closes.iloc[-1]))
                         except TypeError:
                             action, reason = strategy.check_signals(df, current_time_ms)
                             if hasattr(strategy, 'update_excursions'):
                                  strategy.update_excursions(float(closes.iloc[-1]))

                         # Fallback: Check Global Profit Milestones if no primary action
                         if not action and hasattr(strategy, 'check_profit_milestones'):
                             action, reason = strategy.check_profit_milestones(price, live_pos_data)

                         # Extract latest indicator values for the dashboard
                         current_rsi = getattr(strategy, 'last_rsi', None)
                         current_atr = getattr(strategy, 'last_atr', None)
                         prev_rsi = None # Not explicitly tracked unless strategy does it
                     else:
                         # Legacy Fallback
                         current_rsi, prev_rsi = strategy.calculate_rsi(closes)
                         action, reason = strategy.check_signals(current_rsi, current_time_ms)
                         logger.info(f"Analysis: RSI={current_rsi:.2f} (Prev={prev_rsi:.2f}) | Action={action}")

                     # A failed exit from the previous cycle beats anything but a fresh full exit
                     if retry_signal and not (action or "").startswith("EXIT"):
                         action, reason = retry_signal

                     if action:
                         logger.info(f"SIGNAL: {action} - {reason}")
                         
                         # Execute Signal (Order + Alert)
                         existing_trade_id = getattr(strategy, 'trade_id', None)
                         result = execute_strategy_signal(
                             client=client,
                             notifier=notifier,
                             symbol=symbol,
                             action=action,
                             price=price, # Strategy/Signal Price (HA or Standard)
                             market_price=market_price, # Authentic Market Price
                             rsi=current_rsi if current_rsi is not None else getattr(strategy, 'last_cci', None),
                             reason=reason,
                             mode=mode,
                             strategy_name=strategy_name,
                             enable_partial_tp=getattr(strategy, 'enable_partial_tp', False),
                             timeframe=timeframe,
                             atr=current_atr if current_atr else getattr(strategy, 'last_atr', None),
                             sizing_config=symbol_settings,
                             stop_loss_price=getattr(strategy, 'initial_sl_price', None),
                             stop_loss_pct=getattr(strategy, 'stop_loss_pct', None),
                             trade_id=existing_trade_id,
                             strategy_current_position=getattr(strategy, 'current_position', 0),
                             entry_price=getattr(strategy, 'entry_price', None),
                             product=target_prod_init,
                             max_price_seen=getattr(strategy, 'max_price_seen', None),
                             min_price_seen=getattr(strategy, 'min_price_seen', None)
                         )

                         # Capture and store the trade_id (on entry)
                         if result and isinstance(result, dict) and result.get('trade_id'):
                             strategy.trade_id = result.get('trade_id')
                             logger.info(f"[{symbol}] Strategy trade_id updated: {strategy.trade_id}")
                         
                         # Check for successful execution and actual fill price
                         exec_price = price
                         if result and isinstance(result, dict):
                             if result.get('success') and result.get('execution_price'):
                                 exec_price = float(result['execution_price'])
                                 logger.info(f"Using actual execution price for state update: {exec_price}")
                         
                         # Build indicators dictionary for state update
                         # Different strategies have different indicator types
                         indicators = {}
                         if strategy_name.lower() in ["donchian-channel", "donchian_channel", "donchianchannel"]:
                             # Donchian uses upper, lower, atr
                             indicators = {
                                 'upper': getattr(strategy, 'last_upper_channel', 0.0),
                                 'lower': getattr(strategy, 'last_lower_channel', 0.0),
                                 'atr': getattr(strategy, 'last_atr', 0.0)
                             }
                         elif strategy_name.lower() in ["ema-cross", "ema_cross", "emacross"]:
                             # EMA Cross uses fast_ema, slow_ema
                             indicators = {
                                 'fast_ema': getattr(strategy, 'last_fast_ema', 0.0),
                                 'slow_ema': getattr(strategy, 'last_slow_ema', 0.0)
                             }
                         elif strategy_name.lower() in ["ema-channel", "ema_channel", "emachannel"]:
                             # EMA Channel uses upper_band, lower_band, trend_ema
                             indicators = {
                                 'upper_band': getattr(strategy, 'last_upper_band', 0.0),
                                 'lower_band': getattr(strategy, 'last_lower_band', 0.0),
                                 'trend_ema':  getattr(strategy, 'last_trend_ema',  0.0),
                             }
                         else:
                             # Default: RSI-based strategies, or single indicator value
                             # For backward compatibility with strategies expecting single value
                             indicators = current_rsi
                         
                         execution_failed = (
                             result is not None
                             and isinstance(result, dict)
                             and result.get('success') is False
                         )

                         # Execute Action (Update State) with CORRECT ARGUMENTS
                         if action == "MILESTONE_EXIT" and hasattr(strategy, 'handle_milestone_state'):
                             milestone_executed = (
                                 result is not None
                                 and isinstance(result, dict)
                                 and result.get('success')
                                 and (mode == "paper" or result.get('order_placed'))
                             )
                             if milestone_executed:
                                 strategy.handle_milestone_state(reason, exec_price, current_time_ms)
                             else:
                                 logger.warning(
                                     f"[{symbol}] Milestone state NOT marked hit because no milestone order executed."
                                 )
                         elif not execution_failed:
                             strategy.update_position_state(action, current_time_ms, indicators, exec_price, reason=reason)
                         else:
                             logger.warning(f"[{symbol}] State update skipped because execution failed for {action}.")
                             # If an EXIT order failed due to a transient error (e.g. API timeout),
                             # store the action so the next cycle's reconciliation can retry it
                             # automatically rather than waiting for the signal to re-trigger
                             # naturally (which could be an hour away on a 1h strategy).
                             if action.startswith("EXIT") or action in ("PARTIAL_EXIT", "MILESTONE_EXIT"):
                                 strategy.pending_exit_action = action
                                 logger.warning(
                                     f"[{symbol}] pending_exit_action={action} stored. "
                                     f"Next reconciliation cycle will retry the position close."
                                 )
                    else:
                        logger.error(f"Unexpected candle data format: {df.columns}")
                        time.sleep(10)
                        continue

                finally:
                    # Release the cycle lock BEFORE sleeping so the next thread can
                    # immediately start its API work while this thread just sleeps.
                    if cycle_lock is not None and cycle_lock.locked():
                        cycle_lock.release()
                        logger.info(f"[{symbol}] Cycle lock released. Going to sleep.")

                # Sleep until the next 10-minute candle boundary.
                # We do NOT add a per-thread offset here because the cycle_lock
                # naturally staggers threads: each thread starts only after the
                # previous one releases the lock, so they are already spread out.
                current_ts = int(time.time())
                sleep_seconds = 600 - (current_ts % 600)
                
                # --- DASHBOARD OUTPUT ---
                dashboard_lines = []
                dashboard_lines.append("\n" + "="*80)
                dashboard_lines.append(f" {symbol} STRATEGY DASHBOARD  |  {time.strftime('%Y-%m-%d %H:%M:%S')}")
                dashboard_lines.append("="*80)
                
                pos_map = {0: "FLAT", 1: "LONG", -1: "SHORT"}
                pos_str = pos_map.get(strategy.current_position, "UNKNOWN")
                dashboard_lines.append(f" Strategy:     {strategy_name.upper()}")
                dashboard_lines.append(f" Status:       RUNNING ({mode.upper()})")
                dashboard_lines.append(f" Position:     {pos_str}")
                dashboard_lines.append(f" Timeframe:    {timeframe}")
                
                if live_pos_data and float(live_pos_data.get('size', 0)) != 0:
                    sz = float(live_pos_data.get('size', 0))
                    ep = float(live_pos_data.get('entry_price', 0))
                    pnl = float(live_pos_data.get('unrealized_pnl', 0))
                    liq = float(live_pos_data.get('liquidation_price', 0))
                    margin = float(live_pos_data.get('margin', 0))

                    side_str = "LONG" if sz > 0 else "SHORT"
                    dashboard_lines.append(f" Exchange Pos: {side_str} ({abs(sz)} @ ${ep:,.{p_decimals}f})")
                    dashboard_lines.append(f" PnL (Unreal): {pnl:+.{p_decimals}f} USD")

                    # Compute and display PnL% (only meaningful when margin > 0)
                    if margin > 0:
                        live_pnl_pct = (pnl / margin) * 100.0
                        dashboard_lines.append(f" PnL %:        {live_pnl_pct:+.2f}%")

                    dashboard_lines.append(f" Margin Used:  ${margin:,.2f}")
                    dashboard_lines.append(f" Liq Price:    ${liq:,.{p_decimals}f}")
                else:
                    dashboard_lines.append(f" Exchange Pos: FLAT")


                dashboard_lines.append(f" Candle Type:  {'Heikin Ashi' if use_ha else 'Standard'}")
                dashboard_lines.append("-" * 80)
                if strategy_name.lower() in ["btcusd", "double-dip", "doubledip"]:
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   RSI (14):   {getattr(strategy, 'last_rsi', 0.0):.2f}")
                    dashboard_lines.append(f"   ATR (14):   {getattr(strategy, 'last_atr', 0.0):.2f}")
                    if getattr(strategy, 'trailing_stop_level', None):
                        dashboard_lines.append(f"   Trail Stop: ${strategy.trailing_stop_level:,.{p_decimals}f}")
                    if getattr(strategy, 'next_partial_target', None):
                        dashboard_lines.append(f"   Partial TP: ${strategy.next_partial_target:,.{p_decimals}f}")

                elif hasattr(strategy, 'last_cci'): # Check for CCI Strategy
                    cci_len = getattr(strategy, 'cci_length', 30)
                    atr_len = getattr(strategy, 'atr_length', 14)
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   CCI ({cci_len}):   {strategy.last_cci:.2f} (Live)")
                    dashboard_lines.append(f"   EMA (50):   {strategy.last_ema:.{p_decimals}f}")
                    dashboard_lines.append(f"   ATR ({atr_len}):   {strategy.last_atr:.4f}")
                    if hasattr(strategy, 'last_closed_cci'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})")
                         dashboard_lines.append(f"     CCI:      {strategy.last_closed_cci:.2f}")
                         dashboard_lines.append(f"     EMA:      {strategy.last_closed_ema:.{p_decimals}f}")
                elif hasattr(strategy, 'last_rsi') and hasattr(strategy, 'last_ema'): # Check for RSI+EMA Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   RSI (14):   {strategy.last_rsi:.2f}")
                    dashboard_lines.append(f"   EMA (50):   {strategy.last_ema:.{p_decimals}f}")
                    if hasattr(strategy, 'last_closed_rsi'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})")
                         dashboard_lines.append(f"     RSI:      {strategy.last_closed_rsi:.2f}")
                         dashboard_lines.append(f"     EMA:      {strategy.last_closed_ema:.{p_decimals}f}")

                elif hasattr(strategy, 'last_macd_line'): # Check for MACD PSAR Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   MACD Fast:  {getattr(strategy, 'macd_fast', 14)} | Slow: {getattr(strategy, 'macd_slow', 26)} | Sig: {getattr(strategy, 'macd_signal', 9)}")
                    dashboard_lines.append(f"   MACD Hist:  {strategy.last_hist:.4f}")
                    dashboard_lines.append(f"   EMA ({getattr(strategy, 'ema_length', 100)}): {strategy.last_ema:.{p_decimals}f}")
                    dashboard_lines.append(f"   PSAR:       {strategy.last_sar:.{p_decimals}f}")
                elif strategy_name.lower() in ["rsi-200-ema", "rsi_200_ema", "rsi200ema"]: # RSI-200-EMA Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   RSI ({getattr(strategy, 'rsi_length', 17)}):   {strategy.last_rsi:.2f}")
                    dashboard_lines.append(f"   EMA ({getattr(strategy, 'ema_length', 200)}):  {strategy.last_ema:.{p_decimals}f}")
                    dashboard_lines.append(f"   ATR ({getattr(strategy, 'atr_length', 17)}):   {strategy.last_atr:.4f}")
                    if getattr(strategy, 'tp_level', None):
                        dashboard_lines.append(f"   TP Level:   ${strategy.tp_level:,.{p_decimals}f}")
                    if getattr(strategy, 'trailing_stop_level', None):
                        dashboard_lines.append(f"   Trail Stop: ${strategy.trailing_stop_level:,.{p_decimals}f}")
                    if hasattr(strategy, 'last_closed_rsi'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})") 
                         dashboard_lines.append(f"     RSI:      {strategy.last_closed_rsi:.2f}")
                         dashboard_lines.append(f"     EMA:      {strategy.last_closed_ema:.{p_decimals}f}")
                elif strategy_name.lower() in ["rsi-supertrend", "rsi_supertrend", "rsisupertrend"]: # RSI-Supertrend Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   RSI ({getattr(strategy, 'rsi_length', 14)}):   {strategy.last_rsi:.2f}")
                    dashboard_lines.append(f"   Supertrend: ${strategy.last_supertrend:.{p_decimals}f} ({'BULL' if strategy.last_supertrend_dir < 0 else 'BEAR'})")
                    if hasattr(strategy, 'last_closed_rsi'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})") 
                         dashboard_lines.append(f"     RSI:      {strategy.last_closed_rsi:.2f}")
                         dashboard_lines.append(f"     ST:       ${strategy.last_closed_supertrend:.{p_decimals}f} ({'BULL' if strategy.last_closed_supertrend_dir < 0 else 'BEAR'})")
                elif strategy_name.lower() in ["donchian-channel", "donchian_channel", "donchianchannel"]: # Donchian Channel Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   Upper Ch ({getattr(strategy, 'enter_period', 20)}): ${strategy.last_upper_channel:.{p_decimals}f}")
                    dashboard_lines.append(f"   Lower Ch ({getattr(strategy, 'exit_period', 10)}):  ${strategy.last_lower_channel:.{p_decimals}f}")
                    dashboard_lines.append(f"   ATR ({getattr(strategy, 'atr_period', 16)}):     {strategy.last_atr:.4f}")
                    if getattr(strategy, 'tp_level', None):
                        dashboard_lines.append(f"   TP Level:   ${strategy.tp_level:,.{p_decimals}f}")
                    if getattr(strategy, 'trailing_stop_level', None):
                        dashboard_lines.append(f"   Trail Stop: ${strategy.trailing_stop_level:,.{p_decimals}f}")
                    if hasattr(strategy, 'last_closed_upper'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})")
                         dashboard_lines.append(f"     Upper:    ${strategy.last_closed_upper:.{p_decimals}f}")
                         dashboard_lines.append(f"     Lower:    ${strategy.last_closed_lower:.{p_decimals}f}")
                elif strategy_name.lower() in ["ema-cross", "ema_cross", "emacross"]: # EMA Cross Strategy
                    dashboard_lines.append(f"   Price:      ${closes.iloc[-1]:,.{p_decimals}f}")
                    dashboard_lines.append(f"   Fast EMA ({getattr(strategy, 'fast_ema_length', 10)}): ${strategy.last_fast_ema:.{p_decimals}f}")
                    dashboard_lines.append(f"   Slow EMA ({getattr(strategy, 'slow_ema_length', 20)}): ${strategy.last_slow_ema:.{p_decimals}f}")
                    trend = "BULLISH" if strategy.last_fast_ema > strategy.last_slow_ema else "BEARISH"
                    dashboard_lines.append(f"   Trend:      {trend}")
                    if hasattr(strategy, 'last_closed_fast_ema'):
                         dashboard_lines.append(f"   Last Closed ({getattr(strategy, 'last_closed_time_str', '-')})")
                         dashboard_lines.append(f"     Fast EMA: ${strategy.last_closed_fast_ema:.{p_decimals}f}")
                         dashboard_lines.append(f"     Slow EMA: ${strategy.last_closed_slow_ema:.{p_decimals}f}")
                elif strategy_name.lower() in ["bb-breakout", "bb_breakout", "bbbreakout"]: # BB Breakout Strategy
                    price_now = closes.iloc[-1]
                    dashboard_lines.append(f"   Price:      ${price_now:,.{p_decimals}f}")
                    dashboard_lines.append(f"   BB Upper:   ${getattr(strategy, 'last_upper', 0.0):,.{p_decimals}f}")
                    dashboard_lines.append(f"   BB Basis:   ${getattr(strategy, 'last_basis', 0.0):,.{p_decimals}f}")
                    dashboard_lines.append(f"   BB Lower:   ${getattr(strategy, 'last_lower', 0.0):,.{p_decimals}f}")
                    dashboard_lines.append(f"   ATR ({getattr(strategy, 'atr_length', 14)}):     {getattr(strategy, 'last_atr', 0.0):.6f}")
                    sq_str = "ON (coiling)" if getattr(strategy, 'last_squeeze', False) else "OFF"
                    sq_bars = getattr(strategy, '_bars_since_squeeze_fire', 999)
                    sq_bars_str = f"{sq_bars}" if sq_bars < 999 else "n/a"
                    dashboard_lines.append(f"   Squeeze:    {sq_str} | Bars since fire: {sq_bars_str}")
                    rvol_val = getattr(strategy, 'last_rvol', 0.0)
                    rvol_min = getattr(strategy, 'rvol_min', 1.5)
                    rvol_flag = "[OK]" if rvol_val >= rvol_min else "[X]"
                    dashboard_lines.append(f"   RVOL:       {rvol_val:.2f}x (min {rvol_min}x) {rvol_flag}")
                    dashboard_lines.append(f"   EMA ({getattr(strategy, 'ema_length', 100)}):   ${getattr(strategy, 'last_ema', 0.0):,.{p_decimals}f}")
                    htf_ema = getattr(strategy, 'last_htf_ema', 0.0)
                    htf_bias = "BULLISH" if closes.iloc[-1] > htf_ema else "BEARISH"
                    htf_mult = getattr(strategy, 'htf_multiplier', 4)
                    htf_len = getattr(strategy, 'htf_ema_length', 50)
                    dashboard_lines.append(f"   HTF EMA ({htf_mult}x{htf_len}): ${htf_ema:,.{p_decimals}f} [{htf_bias}]")
                    if getattr(strategy, 'use_atr_sl', True) and getattr(strategy, 'trailing_stop_level', None):
                        dashboard_lines.append(f"   Trail Stop: ${strategy.trailing_stop_level:,.{p_decimals}f}")
                    elif not getattr(strategy, 'use_atr_sl', True):
                        dashboard_lines.append(f"   Trail Stop: DISABLED")
                
                dashboard_lines.append("-" * 80)
                
                if action:
                    dashboard_lines.append(f" >>> SIGNAL TRIGGERED: {action}")
                    dashboard_lines.append(f"     Reason: {reason}")
                else:
                    dashboard_lines.append(f" Last Signal: {reason or 'None'}")
                    
                dashboard_lines.append("-" * 80)
                dashboard_lines.append(" RECENT TRADE HISTORY")
                dashboard_lines.append("-" * 80)
                # Header
                label = getattr(strategy, 'indicator_label', "RSI")
                ind_label = f"Ent. {label}"
                x_ind_label = f"Exit {label}"
                dashboard_lines.append(f" {'Type':<8} {'Entry Time':<16} {'Ent. Price':<12} {ind_label:<10} {'Exit Time':<16} {'Exit Price':<12} {x_ind_label:<10} {'Points':<10} {'Status':<10}")
                
                # Helper to calc points
                def get_points_str(trade, current_price=None):
                    try:
                        # Use pre-calculated points if available
                        if trade.get('points') is not None:
                             return f"{float(trade['points']):+.{p_decimals}f}"

                        entry = float(trade.get('entry_price', 0))
                        # Fallback calculation if status matches known types
                        if 'OPEN' in trade['status'] and current_price:
                            current = float(current_price)
                            pts = current - entry if trade['type'] == 'LONG' else entry - current
                            return f"{pts:+.{p_decimals}f}"
                        elif 'CLOSED' in trade['status'] or 'PARTIAL' in trade['status']:
                            exit_p = float(trade.get('exit_price', 0))
                            pts = exit_p - entry if trade['type'] == 'LONG' else entry - exit_p
                            return f"{pts:+.{p_decimals}f}"
                        return "-"
                    except:
                        return "-"

                # Helper to get indicator value
                def get_ind_val(trade, prefix):
                    # Dynamic lookup based on strategy label
                    label = getattr(strategy, 'indicator_label', "RSI").lower()
                    key = f"{prefix}_{label}"
                    
                    # Try specific key first
                    val = trade.get(key)
                    if val is not None:
                        return f"{val:.2f}" if isinstance(val, float) else str(val)
                        
                    # Fallback to RSI/CCI hardcoded check if old data
                    keys_to_try = [f"{prefix}_rsi", f"{prefix}_cci"]
                    for k in keys_to_try:
                        val = trade.get(k)
                        if val is not None:
                            return f"{val:.2f}" if isinstance(val, float) else str(val)
                    return "-"

                # Active Trade first
                if strategy.active_trade:
                    t = strategy.active_trade
                    e_ind = get_ind_val(t, 'entry')
                    e_price = f"{float(t.get('entry_price', 0)):.{p_decimals}f}"
                    pts_str = get_points_str(t, closes.iloc[-1])
                    if t.get('milestone_exit'):
                        # Count how many milestones hit
                        m_hit = getattr(strategy, 'milestone_hit', False)
                        status = "OPEN (M1)" if m_hit else "OPEN"
                    elif t.get('partial_exit'):
                        status = "OPEN (P)"
                    else:
                        status = "OPEN"
                    dashboard_lines.append(f" {t['type']:<8} {t['entry_time']:<16} {e_price:<12} {e_ind:<10} {'-':<16} {'-':<12} {'-':<10} {pts_str:<10} {status:<10}")
                
                # Past trades (last 5, reversed)
                recent_trades = strategy.trades[-5:] if strategy.trades else []
                for t in reversed(recent_trades):
                    e_ind = get_ind_val(t, 'entry')
                    x_ind = get_ind_val(t, 'exit')
                    e_price = f"{float(t.get('entry_price', 0)):.{p_decimals}f}"
                    # Handle None values for exit_price and exit_time
                    exit_price_val = t.get('exit_price')
                    x_price = f"{float(exit_price_val):.{p_decimals}f}" if exit_price_val is not None and exit_price_val != '-' else '-'
                    exit_time_val = t.get('exit_time')
                    x_time = str(exit_time_val) if exit_time_val is not None and exit_time_val != '-' else '-'
                    pts_str = get_points_str(t)
                    status = t['status']
                    if t.get('partial_exit'):
                         status += " (P)"
                    dashboard_lines.append(f" {t['type']:<8} {t['entry_time']:<16} {e_price:<12} {e_ind:<10} {x_time:<16} {x_price:<12} {x_ind:<10} {pts_str:<10} {status:<10}")
                    
                dashboard_lines.append("-" * 80)
                
                # Log the dashboard properly as a single multiline string so it goes to the correct specific symbol file
                # The logger will automatically echo this to the terminal as well, preventing duplicate outputs.
                logger.info("\n".join(dashboard_lines))
                
                print(f"sleeping for {sleep_seconds}s...")
                time.sleep(sleep_seconds)
                
            except Exception as e:
                error_msg = str(e)
                # Detect exhausted-retry situations (exchange overload / transient API errors)
                # The _make_direct_request already applied exponential backoff internally,
                # so by the time we get here the exchange was truly unavailable for a while.
                # Give it a full 5-minute cooldown before trying the next strategy cycle.
                if "retries" in error_msg.lower() or "400" in error_msg or "busy" in error_msg.lower():
                    logger.warning(
                        f"Exchange appears busy or overloaded. "
                        f"Backing off for 5 minutes before next cycle. Error: {e}"
                    )
                    time.sleep(300)  # 5-minute cooldown for exchange overload
                else:
                    # Generic strategy-loop error – shorter pause and retry
                    logger.error(f"Error in strategy loop: {e}")
                    time.sleep(60)  # 1-minute pause for other errors

    except KeyboardInterrupt:
        logger.info("Stopping strategy...")
        notifier.send_status_message(f"Strategy Stopped (Terminal)", f"{symbol} {strategy_name} ({timeframe}) stopped by user.")


# ---------------------------------------------------------------------------
# Per-symbol log handler helper (used in multi-coin mode)
# ---------------------------------------------------------------------------

class _ThreadFilter(logging.Filter):
    """
    logging.Filter that accepts only records emitted from the calling thread.

    In multi-coin mode every coin runs in its own thread.  Attaching this
    filter to a per-symbol RotatingFileHandler ensures that only log records
    produced by that thread are written to the symbol's log file, even though
    all threads share the same root logger.
    """

    def __init__(self, thread_id: int):
        super().__init__()
        self._thread_id = thread_id

    def filter(self, record: logging.LogRecord) -> bool:  # type: ignore[override]
        return threading.get_ident() == self._thread_id


def _add_per_symbol_log_handler(
    symbol: str,
    log_file: str,
    log_max_bytes: int,
    log_backup_count: int,
) -> None:
    """
    Attach a RotatingFileHandler to the root logger that writes only this
    thread's log records to `log_file`.

    Called once per symbol thread during startup in multi-coin mode.
    The handler is filtered to the current thread so each coin's records
    stay in their own file (e.g. logs/pi.log, logs/pippin.log, ...).

    Args:
        symbol:           Trading symbol (used for log messages only).
        log_file:         Destination log file path.
        log_max_bytes:    Max file size before rotation (from config).
        log_backup_count: Number of backup files to keep (from config).
    """
    log_path = Path(log_file)
    try:
        log_path.parent.mkdir(parents=True, exist_ok=True)
    except OSError as e:
        logger.warning(f"[{symbol}] Error creating log directory {log_path.parent}: {e}")
        return

    try:
        handler = RotatingFileHandler(
            log_file, maxBytes=log_max_bytes, backupCount=log_backup_count
        )
        handler.setFormatter(HumanReadableFormatter(use_colors=False))
        # Only write log records that originate from this specific thread.
        handler.addFilter(_ThreadFilter(threading.get_ident()))

        root_logger = logging.getLogger()
        root_logger.addHandler(handler)

        logger.info(f"[{symbol}] Per-symbol log handler attached: {log_file}")
    except OSError as e:
        logger.warning(f"[{symbol}] Could not attach log handler to {log_file} (Permission denied or is a directory). Skipping file log. Error: {e}")


# ---------------------------------------------------------------------------
# Multi-coin runner
# ---------------------------------------------------------------------------

def run_multi_symbol_terminal(
    config: Config,
    strategy_name: str,
    symbols_config: List[Dict[str, Any]],
    mode: str,
) -> None:
    """
    Run one strategy instance per symbol, each in its own daemon thread.

    All threads share a **single** DeltaRestClient instance.  Because
    DeltaRestClient's internal RateLimiter uses threading.Lock, API calls
    are automatically serialized across threads — no file-lock or external
    mutex needed.  This prevents the simultaneous API burst that occurs when
    five separate services all start at reboot.

    Each symbol gets:
      - Its own strategy instance (independent state, no cross-coin interference).
      - Its own per-symbol log file (same files as the old dedicated services).
      - Its own Discord startup message (same behaviour as before).

    Args:
        config:         Application configuration.
        strategy_name:  Strategy key (e.g. 'donchian_channel').
        symbols_config: List of dicts from settings.yaml multi_coin section:
                          [{'symbol': 'BIOUSD', 'timeframe': '4h',
                            'candle_type': 'standard', 'log_file': 'logs/bio.log'}, ...]
        mode:           'live' or 'paper'.
    """
    if not symbols_config:
        logger.error("run_multi_symbol_terminal: no symbols configured — nothing to run.")
        return

    # One shared DeltaRestClient → one shared RateLimiter with threading.Lock.
    # All per-coin threads call the same client, so API calls are serialised
    # by the existing lock without any additional machinery.
    shared_client = DeltaRestClient(config)
    # NotificationManager is stateless (sends webhooks); safe to share.
    shared_notifier = NotificationManager(config)

    logger.info(
        f"Starting multi-coin service: strategy={strategy_name}, "
        f"symbols={[s['symbol'] for s in symbols_config]}, mode={mode}"
    )

    # Fetch wallet balance ONCE here — all threads display the same account balance,
    # so there is no need for each of the 5 symbol threads to call get_wallet_balance()
    # independently. This saves 4 redundant authenticated API calls at startup.
    shared_wallet_balance_str = "N/A"
    try:
        logger.info("Fetching wallet balance once for all symbol threads...")
        wallet_data = shared_client.get_wallet_balance()
        collateral_currency = "USD"
        balance_obj = {}
        if isinstance(wallet_data, list):
            balance_obj = next((b for b in wallet_data if b.get('asset_symbol') == collateral_currency), {})
        elif isinstance(wallet_data, dict):
            data_source = wallet_data.get('result', wallet_data)
            if isinstance(data_source, list):
                balance_obj = next((b for b in data_source if b.get('asset_symbol') == collateral_currency), {})
            elif isinstance(data_source, dict):
                balance_obj = data_source if data_source.get('asset_symbol') == collateral_currency else data_source.get(collateral_currency, {})
        if balance_obj:
            shared_wallet_balance_str = f"${float(balance_obj.get('available_balance', 0.0)):,.2f}"
        else:
            # Fallback: use the first available asset balance
            data_source = wallet_data.get('result', wallet_data) if isinstance(wallet_data, dict) else wallet_data
            if isinstance(data_source, list) and data_source:
                fb = data_source[0]
                shared_wallet_balance_str = f"${float(fb.get('available_balance', 0.0)):,.2f} ({fb.get('asset_symbol', '?')})"
        logger.info(f"Shared wallet balance for all threads: {shared_wallet_balance_str}")
    except Exception as e:
        logger.warning(f"Failed to fetch shared wallet balance: {e}")
    # Cycle lock — ensures only ONE symbol thread runs its API-heavy phase at a time.
    # Each thread acquires this lock at the start of its candle fetch and releases it
    # just before sleeping, so the next thread can immediately start its cycle.
    # This completely eliminates the API burst that occurred when all 5 threads woke
    # on the same 10-minute candle boundary simultaneously.
    cycle_lock = threading.Lock()

    threads: List[threading.Thread] = []
    for idx, sym_cfg in enumerate(symbols_config):
        symbol = sym_cfg["symbol"]
        timeframe = sym_cfg.get("timeframe", "1h")
        candle_type = sym_cfg.get("candle_type", "heikin-ashi")
        log_file = sym_cfg.get("log_file")  # e.g. "logs/pi.log"
        
        # Per-symbol mode override (falls back to the group-level mode)
        thread_mode = sym_cfg.get("mode", mode)

        t = threading.Thread(
            target=run_strategy_terminal,
            args=(config, strategy_name, symbol, thread_mode, candle_type, timeframe),
            kwargs={
                "shared_client": shared_client,
                "shared_notifier": shared_notifier,
                "log_file": log_file,
                # Pass the pre-fetched balance so each thread skips its own API call.
                "prefetched_wallet_balance_str": shared_wallet_balance_str,
                # Shared cycle lock — only one symbol runs its API cycle at a time.
                "cycle_lock": cycle_lock,
                "symbol_settings": sym_cfg
            },
            # Thread name = symbol so it appears in stack traces / debug output.
            name=symbol,
            # Daemon threads are terminated automatically when the main thread exits
            # (e.g. on Ctrl-C / SIGTERM from systemd).
            daemon=True,
        )
        threads.append(t)
        logger.info(f"Prepared thread for {symbol} ({strategy_name}, {timeframe}, {candle_type})")

    # Start all threads.  They will block on the first API call if the shared
    # RateLimiter lock is already held by another thread — no burst.
    for t in threads:
        t.start()
        logger.info(f"Thread started: {t.name}")

    # Block the main thread until all symbol threads finish (they run forever
    # unless interrupted).  KeyboardInterrupt / SIGTERM will propagate and the
    # daemon threads will be cleaned up automatically.
    try:
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        logger.info("Multi-coin service interrupted — shutting down all symbol threads.")


def run_master_terminal(
    config: Config,
    mode: str,
) -> None:
    """
    Run ALL strategies and symbols configured in settings.yaml multi_coin section.

    All strategy/symbol combinations share:
      - A single DeltaRestClient (and its internal RateLimiter).
      - A single threading.Lock (cycle_lock) for one-at-a-time API cycles.
      - A single startup wallet balance fetch.

    This ensures that when the Pi reboots, all configured assets start in
    a strictly serialized sequence, preventing any rate-limit bursts.
    """
    multi_coin_cfg = config.settings.get("multi_coin", {})
    if not multi_coin_cfg:
        logger.error("run_master_terminal: 'multi_coin' section missing in settings.yaml")
        return

    shared_client = DeltaRestClient(config)
    shared_notifier = NotificationManager(config)

    logger.info("Starting Master Multi-Strategy service...")

    # Fetch wallet balance ONCE for all strategies and coins
    shared_wallet_balance_str = "N/A"
    try:
        logger.info("Master Service: Fetching shared wallet balance once for all threads...")
        wallet_data = shared_client.get_wallet_balance()
        collateral_currency = "USD"
        balance_obj = {}
        if isinstance(wallet_data, list):
            balance_obj = next(
                (b for b in wallet_data if b.get("asset_symbol") == collateral_currency), {}
            )
        elif isinstance(wallet_data, dict):
            data_source = wallet_data.get("result", wallet_data)
            if isinstance(data_source, list):
                balance_obj = next(
                    (b for b in data_source if b.get("asset_symbol") == collateral_currency), {}
                )
            elif isinstance(data_source, dict):
                balance_obj = (
                    data_source
                    if data_source.get("asset_symbol") == collateral_currency
                    else data_source.get(collateral_currency, {})
                )
        if balance_obj:
            shared_wallet_balance_str = (
                f"${float(balance_obj.get('available_balance', 0.0)):,.2f}"
            )
        else:
            data_source = (
                wallet_data.get("result", wallet_data)
                if isinstance(wallet_data, dict)
                else wallet_data
            )
            if isinstance(data_source, list) and data_source:
                fb = data_source[0]
                shared_wallet_balance_str = f"${float(fb.get('available_balance', 0.0)):,.2f} ({fb.get('asset_symbol', '?')})"
        logger.info(f"Master Service: Shared wallet balance: {shared_wallet_balance_str}")
    except Exception as e:
        logger.warning(f"Master Service: Failed to fetch shared wallet balance: {e}")

    # Shared global cycle lock across ALL strategies and ALL symbols
    cycle_lock = threading.Lock()

    threads: List[threading.Thread] = []

    # Iterate through each strategy type (e.g., 'donchian_channel', 'bb_breakout')
    for strat_key, strat_cfg in multi_coin_cfg.items():
        if not isinstance(strat_cfg, dict):
            continue

        # Strategy-level mode override (falls back to global mode)
        strategy_mode = strat_cfg.get("mode", mode)

        symbols_list = strat_cfg.get("symbols", [])
        if not symbols_list:
            continue

        for sym_cfg in symbols_list:
            symbol = sym_cfg["symbol"]
            timeframe = sym_cfg.get("timeframe", "1h")
            candle_type = sym_cfg.get("candle_type", "heikin-ashi")
            log_file = sym_cfg.get("log_file")

            # Symbol-level mode override (falls back to strategy-level, then global)
            thread_mode = sym_cfg.get("mode", strategy_mode)

            t = threading.Thread(
                target=run_strategy_terminal,
                args=(config, strat_key, symbol, thread_mode, candle_type, timeframe),
                kwargs={
                    "shared_client": shared_client,
                    "shared_notifier": shared_notifier,
                    "log_file": log_file,
                    "prefetched_wallet_balance_str": shared_wallet_balance_str,
                    "cycle_lock": cycle_lock,
                    "symbol_settings": sym_cfg,
                },
                name=f"{strat_key}_{symbol}",
                daemon=True,
            )
            threads.append(t)
            logger.info(f"Master Service: Prepared thread for {symbol} ({strat_key})")

    if not threads:
        logger.error("Master Service: No threads were prepared. Check your multi_coin config.")
        return

    # Start background thread for daily coin scanning at 10:00 AM local time
    scanner_thread = threading.Thread(
        target=_run_daily_coin_scanner_loop,
        args=(config, shared_client, shared_notifier),
        name="daily_coin_scanner",
        daemon=True
    )
    scanner_thread.start()
    logger.info("Master Service: Daily Coin Scanner thread spawned")

    # Start all threads
    for t in threads:
        t.start()
        logger.info(f"Master Service: Thread started: {t.name}")

    # Block until interrupted
    try:
        for t in threads:
            t.join()
    except KeyboardInterrupt:
        logger.info("Master Service interrupted — shutting down all threads.")


def _get_seconds_until_next_10am() -> float:
    """Calculate the number of seconds until the next 10:00 AM local time."""
    from datetime import datetime, timedelta
    now = datetime.now()
    target = now.replace(hour=10, minute=0, second=0, microsecond=0)
    if now >= target:
        target += timedelta(days=1)
    return (target - now).total_seconds()


def _send_scanner_discord_messages(notifier: "NotificationManager", qualified: list, warnings: list):
    """Format and send Discord embeds for new coin selections and removal alerts."""
    if qualified:
        lines = ["New perpetual contracts detected and qualified on 2H Heikin Ashi:\n"]
        for idx, q in enumerate(qualified, 1):
            filters = q.get("filters", {})
            ema20_pass = "Pass" if filters.get("ema20", True) else "Fail"
            oi_pass = "Pass" if filters.get("oi_growth", True) else "Fail"
            rvol_pass = "Pass" if filters.get("rvol", True) else "Fail"
            adx_pass = "Pass" if filters.get("adx", True) else "Fail"
            adr_pass = "Pass" if filters.get("adr", True) else "Fail"
            vol_pass = "Pass" if filters.get("volume", True) else "Fail"
            
            line = (
                f"{idx}. **{q['symbol']}** (Score: **{q['score']}**)\n"
                f"   • **Listing Age**: {q['age_days']} days (Threshold: 7 to 30 days)\n"
                f"   • **24H Volume**: ${q['volume_24h']/1e6:.2f}M (Threshold: > $10.0M) ({vol_pass})\n"
                f"   • **RVOL**: {q['rvol']} (Threshold: > 2.0) ({rvol_pass})\n"
                f"   • **ADX(14)**: {q['adx']} (Threshold: > 25.0) ({adx_pass})\n"
                f"   • **ATR% (ADR)**: {q['adr_pct']}% (Threshold: > 8.0%) ({adr_pass})\n"
                f"   • **EMA(20) Filter**: Price (${q['last_close_ha']}) > EMA(20) (${q['last_ema20']}) ({ema20_pass})\n"
                f"   • **OI Growth**: {q['consecutive_oi_days']} consecutive up-days ({oi_pass})\n"
            )
            lines.append(line)
        lines.append("\n*To trade these coins, add them manually to `config/settings.yaml` under `multi_coin.donchian_channel` and `single_coin`.*")
        notifier.send_status_message(
            title="Delta Bot - New Coin Listing Qualified",
            message="\n".join(lines),
            order_placement_enabled=True,
            use_ansi=False
        )

    if warnings:
        for w in warnings:
            lines = [
                f"Monitored coin **{w['symbol']}** has met removal criteria:\n",
                f"   • **Triggered Rules**: {', '.join(w['reasons'])}\n",
                f"   • **24H Volume**: ${w['volume_24h']/1e6:.2f}M (Threshold: > $10.0M)\n",
                f"   • **OI Status**: ${w['oi_value_usd']/1e6:.2f}M (Peak: ${w['peak_oi']/1e6:.2f}M)\n",
                f"   • **ADX(14)**: {w['adx']:.2f}\n",
                f"   • **ATR%**: {w['atr_pct']:.2f}%\n"
            ]
            lines.append("\n*This coin has been automatically deleted from the monitored list. Please consider removing this coin from the active trading strategy in `settings.yaml`.*")
            notifier.send_status_message(
                title="Delta Bot - Monitored Coin Removal Alert",
                message="\n".join(lines),
                order_placement_enabled=False,
                use_ansi=False
            )


def _run_daily_coin_scanner_loop(config: "Config", client: "DeltaRestClient", notifier: "NotificationManager"):
    """Background thread loop for daily coin scanner."""
    logger.info("Daily Coin Scanner thread is active.")
    from core.coin_scanner import NewCoinScanner
    import time
    
    # Start with a short delay on bot launch so strategy threads complete initial startups
    time.sleep(30)
    
    try:
        scanner = NewCoinScanner(client, config)
        logger.info("Checking if startup coin scan is required...")
        res = scanner.run_startup_check_if_needed()
        if res:
            logger.info("Startup coin scan complete. Sending notifications...")
            qualified, warnings = res
            _send_scanner_discord_messages(notifier, qualified, warnings)
    except Exception as e:
        logger.error(f"Error during startup coin scanner run: {e}", exc_info=True)

    while True:
        sleep_secs = _get_seconds_until_next_10am()
        logger.info(f"Daily Coin Scanner sleeping for {sleep_secs:.1f}s until next 10:00 AM local time.")
        time.sleep(sleep_secs)
        
        try:
            logger.info("Executing scheduled Daily Coin Scan...")
            scanner = NewCoinScanner(client, config)
            qualified, warnings = scanner.run_daily_scan()
            
            logger.info(f"Daily scan finished. {len(qualified)} qualified, {len(warnings)} removal warnings.")
            _send_scanner_discord_messages(notifier, qualified, warnings)
        except Exception as e:
            logger.error(f"Error in Daily Coin Scanner execution loop: {e}", exc_info=True)

