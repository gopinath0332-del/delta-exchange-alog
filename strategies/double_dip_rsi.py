import logging
from typing import Dict, Optional, Tuple, Any

import pandas as pd
import ta
import numpy as np
from core.config import get_config
from core.candle_utils import get_closed_candle_index
from strategies.base_strategy import BaseStrategy
from core.persistence import save_strategy_state, load_strategy_state, clear_strategy_state

logger = logging.getLogger(__name__)

class DoubleDipRSIStrategy(BaseStrategy):
    """
    Double-Dip RSI Strategy for BTCUSD.
    
    Updated Logic:
    - Long Entry: RSI crosses above 70
    - Long Exit: RSI < 40 OR Trailing Stop OR Fixed Stop
    - Short Entry: RSI crosses below 30 (optional duration condition)
    - Short Exit: RSI > 35 OR Trailing Stop OR Fixed Stop
    - Fixed Stop: stop_loss_pct of margin, placed on the exchange at entry
    - Partial Exit (50%): Entry +/- (ATR * Multiplier)
    - After any exit, the next entry needs a candle that closed after it
    """
    
    def __init__(self, symbol: str = "BTCUSD"):
        super().__init__(symbol, "double_dip_rsi")
        
        # Load Config
        config = get_config()
        cfg = config.settings.get("strategies", {}).get("double_dip_rsi", {})

        # Parameters
        self.rsi_period = cfg.get("rsi_period", 14)
        self.long_entry_level = cfg.get("long_entry_level", 70.0)
        self.long_exit_level = cfg.get("long_exit_level", 40.0)
        self.short_entry_level = cfg.get("short_entry_level", 30.0)
        self.short_exit_level = cfg.get("short_exit_level", 35.0)
        self.entry_on_cross = cfg.get("entry_on_cross", True)  # False: enter whenever RSI is beyond the level
        
        # New Parameters
        self.atr_length = cfg.get("atr_length", 14)
        self.atr_mult_tp = cfg.get("atr_mult_tp", 4.0)
        self.trail_atr_mult = cfg.get("trail_atr_mult", 4.0)
        self.enable_partial_tp = cfg.get("enable_partial_tp", True)  # Enable partial TP by default
        self.partial_pct = cfg.get("partial_pct", 0.5)
        self.stop_loss_pct = cfg.get("stop_loss_pct", None)  # Fraction of margin, e.g. 0.25
        
        self.indicator_label = "RSI"
        
        # Timeframe (set by runner, defaults to 1h)
        self.timeframe = "1h"

        # Duration Condition
        self.require_prev_long_min_duration = cfg.get("require_prev_long_min_duration", True)
        self.min_days_long = cfg.get("min_days_long", 2)
        
        # State
        self.last_long_entry_time = None
        self.last_long_duration = 0.0
        self.partial_exit_done = False
        self._closed_ts = None  # Last closed candle seen
        self._held_ts = None  # Last closed candle seen while holding a position
        
        # Dashboard/Live State
        self.last_rsi = 0.0
        self.last_atr = 0.0
        self.next_partial_target = None # Tracks next partial TP level
        
        # Persistence
        self._load_from_disk()
        
    def _fixed_stop(self, price: float, direction: int) -> Optional[float]:
        """Fixed stop price for a long (1) or short (-1) entered at price."""
        if self.stop_loss_pct is None:
            return None
        return price * (1 - direction * self.stop_loss_pct / self.leverage)

    def _update_trail(self, closed_price: float, closed_atr: float):
        """Move the trailing stop towards the price, never away from it."""
        side = self.current_position
        level = closed_price - side * closed_atr * self.trail_atr_mult
        if self.trailing_stop_level is None or side * (level - self.trailing_stop_level) > 0:
            self.trailing_stop_level = level

    def _closed_candle_action(self, prev_rsi: float, rsi: float) -> Tuple[Optional[str], str]:
        """RSI exits and entries, decided on the last closed candle (live and backtest)."""
        if self.current_position == 1:
            if rsi < self.long_exit_level:
                return "EXIT_LONG", f"RSI Exit: {rsi:.2f} < {self.long_exit_level}"
            return None, ""
        if self.current_position == -1:
            if rsi > self.short_exit_level:
                return "EXIT_SHORT", f"RSI Exit: {rsi:.2f} > {self.short_exit_level}"
            return None, ""

        # RSI is stale until a candle closes after the exit: without this, a stopped-out
        # trade is re-opened on the same signal at the next 10-minute check.
        if self._held_ts is not None and self._closed_ts <= self._held_ts:
            return None, ""

        verb = "crossed" if self.entry_on_cross else "is"
        if rsi > self.long_entry_level and (not self.entry_on_cross or prev_rsi <= self.long_entry_level):
            return "ENTRY_LONG", f"RSI {verb} above {self.long_entry_level}: {prev_rsi:.2f} -> {rsi:.2f}"

        if rsi < self.short_entry_level and (not self.entry_on_cross or prev_rsi >= self.short_entry_level):
            # A duration of 0 means no long since the last short: allowed, as in the Pine original
            min_duration = self.min_days_long * 24 * 60 * 60 * 1000
            if self.require_prev_long_min_duration and 0 < self.last_long_duration < min_duration:
                return None, ""
            return "ENTRY_SHORT", f"RSI {verb} below {self.short_entry_level}: {prev_rsi:.2f} -> {rsi:.2f}"
        return None, ""

    def calculate_indicators(self, df: pd.DataFrame):
        """Calculate Technical Indicators (RSI, ATR)."""
        # Ensure we have enough data
        if len(df) < max(self.rsi_period, self.atr_length) + 1:
             return df
        
        df = df.copy() # Avoid SettingWithCopyWarning
        
        # RSI
        df['rsi'] = ta.momentum.rsi(df['close'], window=self.rsi_period)
        
        # ATR
        # ta library ATR might require high/low/close
        if 'high' in df.columns and 'low' in df.columns:
            df['atr'] = ta.volatility.average_true_range(
                high=df['high'], 
                low=df['low'], 
                close=df['close'], 
                window=self.atr_length
            )
        else:
            # Fallback if only close exists (approximate)
            df['atr'] = df['close'].diff().abs().rolling(window=self.atr_length).mean()
            
        return df

    def calculate_rsi(self, prices: pd.Series) -> Tuple[float, float]:
        """Legacy helper for testing."""
        rsi_series = ta.momentum.rsi(prices, window=self.rsi_period)
        if len(rsi_series) < 2:
            return 0.0, 0.0
        return float(rsi_series.iloc[-1]), float(rsi_series.iloc[-2])

    def check_signals(self, df_or_rsi: Any, current_time_ms: float) -> Tuple[Optional[str], str]:
        """
        Check for entry/exit signals. Supports both legacy float RSI and modern DataFrame signatures.
        """
        if not isinstance(df_or_rsi, pd.DataFrame):
            # Legacy/test path (level check only; the runner always passes a DataFrame)
            rsi = float(df_or_rsi)
            action = None
            reason = ""
            if self.current_position == 0:
                if rsi > self.long_entry_level:
                    action = "ENTRY_LONG"
                    reason = f"RSI Entry: {rsi:.2f} > {self.long_entry_level}"
                elif rsi < self.short_entry_level:
                    short_allowed = True
                    if self.require_prev_long_min_duration:
                        ms_per_day = 24 * 60 * 60 * 1000
                        threshold = self.min_days_long * ms_per_day
                        if self.last_long_duration < threshold:
                            short_allowed = False
                    if short_allowed:
                        action = "ENTRY_SHORT"
                        reason = f"RSI Entry: {rsi:.2f} < {self.short_entry_level}"
            elif self.current_position == 1:
                if rsi < self.long_exit_level:
                    action = "EXIT_LONG"
                    reason = f"RSI Exit: {rsi:.2f} < {self.long_exit_level}"
            elif self.current_position == -1:
                if rsi > self.short_exit_level:
                    action = "EXIT_SHORT"
                    reason = f"RSI Exit: {rsi:.2f} > {self.short_exit_level}"
            return action, reason

        df = df_or_rsi
        # 1. Update Indicators
        df = self.calculate_indicators(df)
        
        if len(df) < 5 or 'rsi' not in df.columns:
            return None, ""
        
        # 2. Get Closed Candle Index
        closed_idx = get_closed_candle_index(df, current_time_ms, self.timeframe)
        
        # Get both closed and current candle data
        closed_candle = df.iloc[closed_idx]
        current_candle = df.iloc[-1]  # For trailing stop price checks only
        
        # Safe access to CLOSED candle indicators (for entry/exit signals)
        try:
            closed_rsi = float(closed_candle['rsi'])
            closed_atr = float(closed_candle['atr'])
            closed_price = float(closed_candle['close'])
            prev_rsi = float(df['rsi'].iloc[closed_idx - 1])
            self._closed_ts = float(closed_candle['time'])
        except (KeyError, ValueError, TypeError):
            logger.warning("Missing indicator data in closed candle")
            return None, ""
        
        # Current candle data (for trailing stop hit detection)
        try:
            current_high = float(current_candle['high'])
            current_low = float(current_candle['low'])
            current_price = float(current_candle['close'])
        except (KeyError, ValueError, TypeError):
            logger.warning("Missing price data in current candle")
            return None, ""
        
        # Update dashboard values with closed candle data
        self.last_rsi = closed_rsi
        self.last_atr = closed_atr
        
        if self.current_position != 0:
            self._held_ts = self._closed_ts

        action = None
        reason = ""
        
        # --- LOGIC ---
        
        # ---------------------------------------------------------------------
        # LONG LOGIC
        # ---------------------------------------------------------------------
        if self.current_position == 1: # ALREADY LONG
            # 1. Partial Exit Logic
            # Target calculated from CLOSED candle ATR for stability
            entry_price = float(self.active_trade.get('entry_price', 0)) if self.active_trade else 0
            
            if self.enable_partial_tp and entry_price > 0 and not self.partial_exit_done:
                # Use CLOSED ATR for target calculation
                tp_target = entry_price + (closed_atr * self.atr_mult_tp)
                self.next_partial_target = tp_target
                # Check if current High hit TP (real-time check for better fills)
                if current_high >= tp_target:
                    action = "EXIT_LONG_PARTIAL"
                    reason = f"Partial TP Hit: Price {current_high:.2f} >= {tp_target:.2f} (Entry: {entry_price:.2f} + {self.atr_mult_tp}*ATR)"
                    return action, reason # Priority Return
            
            # 2. Trailing Stop Logic
            # Level calculated from CLOSED candle for stability
            # Hit detection uses current price for real-time protection
            
            self._update_trail(closed_price, closed_atr)
                    
            # Check Hit: Current Low <= Trail (real-time protection)
            if current_low <= self.trailing_stop_level:
                action = "EXIT_LONG"
                reason = f"Trailing Stop Hit: Low {current_low:.2f} <= {self.trailing_stop_level:.2f}"
                return action, reason
                
        # ---------------------------------------------------------------------
        # SHORT LOGIC
        # ---------------------------------------------------------------------
        if self.current_position == -1: # ALREADY SHORT
            # 1. Partial Exit Logic
            # Target calculated from CLOSED candle ATR
            entry_price = float(self.active_trade.get('entry_price', 0)) if self.active_trade else 0
            
            if self.enable_partial_tp and entry_price > 0 and not self.partial_exit_done:
                # Use CLOSED ATR for target calculation
                tp_target = entry_price - (closed_atr * self.atr_mult_tp)
                self.next_partial_target = tp_target
                # Check if current Low hit TP (real-time check)
                if current_low <= tp_target:
                    action = "EXIT_SHORT_PARTIAL"
                    reason = f"Partial TP Hit: Price {current_low:.2f} <= {tp_target:.2f}"
                    return action, reason 
            
            # 2. Trailing Stop Logic
            # Level calculated from CLOSED candle, hit checked with current price
            self._update_trail(closed_price, closed_atr)
            
            # Check Hit: Current High >= Trail (real-time protection)
            if current_high >= self.trailing_stop_level:
                 action = "EXIT_SHORT"
                 reason = f"Trailing Stop Hit: High {current_high:.2f} >= {self.trailing_stop_level:.2f}"
                 return action, reason

        # RSI exits and entries
        action, reason = self._closed_candle_action(prev_rsi, closed_rsi)
        if action in ("ENTRY_LONG", "ENTRY_SHORT"):
            self.trailing_stop_level = None
            self.next_partial_target = None
            # Runner sends this to the exchange if the order reply has no fill price
            self.initial_sl_price = self._fixed_stop(closed_price, 1 if action == "ENTRY_LONG" else -1)
        return action, reason

    def update_position_state(self, action: str, current_time_ms: float, current_rsi: float = 0.0, price: float = 0.0, reason: str = ""):
        """Update internal state based on executed action."""
        import datetime
        
        def format_time(ts_ms):
            return datetime.datetime.fromtimestamp(ts_ms/1000).strftime('%d-%m-%y %H:%M')

        if action.startswith("ENTRY"):
            self._held_ts = self._closed_ts

        if action == "ENTRY_LONG":
            self.current_position = 1
            self.last_long_entry_time = current_time_ms
            self.partial_exit_done = False
            self.entry_price = price
            self.initial_sl_price = self._fixed_stop(price, 1)
            
            self.active_trade = {
                "type": "LONG",
                "entry_time": format_time(current_time_ms),
                "entry_rsi": current_rsi,
                "entry_price": price,
                "entry_atr": self.last_atr,
                "exit_time": None,
                "exit_rsi": None,
                "exit_price": None,
                "status": "OPEN",
                "partial_exit_done": False
            }
            
        elif action == "ENTRY_SHORT":
            self.current_position = -1
            self.last_long_duration = 0.0 # Reset per logic
            self.partial_exit_done = False
            self.entry_price = price
            self.initial_sl_price = self._fixed_stop(price, -1)
            
            self.active_trade = {
                "type": "SHORT",
                "entry_time": format_time(current_time_ms),
                "entry_rsi": current_rsi,
                "entry_price": price,
                "entry_atr": self.last_atr,
                "exit_time": None,
                "exit_rsi": None,
                "exit_price": None,
                "status": "OPEN",
                "partial_exit_done": False
            }
            
        elif action == "EXIT_LONG_PARTIAL":
            self.partial_exit_done = True
            self.next_partial_target = None # Clear target after hit
            if self.active_trade:
                self.active_trade['partial_exit_done'] = True
                
                # Log a "Partial" record in history
                partial_trade = self.active_trade.copy()
                partial_trade["exit_time"] = format_time(current_time_ms)
                partial_trade["exit_price"] = price
                partial_trade["exit_rsi"] = current_rsi
                partial_trade["status"] = "PARTIAL" # Distinct status for table
                partial_trade["points"] = price - float(self.active_trade['entry_price']) # Approx points
                
                self.trades.append(partial_trade)
                
        elif action == "EXIT_SHORT_PARTIAL":
            self.partial_exit_done = True
            self.next_partial_target = None # Clear target after hit
            if self.active_trade:
                self.active_trade['partial_exit_done'] = True
                
                # Log a "Partial" record in history
                partial_trade = self.active_trade.copy()
                partial_trade["exit_time"] = format_time(current_time_ms)
                partial_trade["exit_price"] = price
                partial_trade["exit_rsi"] = current_rsi
                partial_trade["status"] = "PARTIAL"
                partial_trade["points"] = float(self.active_trade['entry_price']) - price
                
                self.trades.append(partial_trade)

        elif action == "EXIT_LONG":
            self.current_position = 0
            if self.last_long_entry_time:
                self.last_long_duration = current_time_ms - self.last_long_entry_time
            self.last_long_entry_time = None
            self.trailing_stop_level = None
            self.next_partial_target = None
            self.trade_id = None
            self.entry_price = None
            self.partial_exit_done = False
            self.initial_sl_price = None
            
            if self.active_trade:
                self.active_trade["exit_time"] = format_time(current_time_ms)
                self.active_trade["exit_rsi"] = current_rsi
                self.active_trade["exit_price"] = price
                
                # Annotate Status
                if reason.startswith("Fixed SL"):
                    status_note = "FIXED SL"
                elif reason.startswith("Trailing Stop"):
                    status_note = "TRAIL SL"
                elif self.active_trade.get('partial_exit_done') or self.partial_exit_done:
                    status_note = "CLOSED (P)"
                else:
                    status_note = "CLOSED"
                
                # Calculate Points
                entry = float(self.active_trade['entry_price'])
                points = price - entry
                
                self.active_trade["points"] = points
                self.active_trade["status"] = status_note
                self.trades.append(self.active_trade)
                self.active_trade = None
            
        elif action == "EXIT_SHORT":
            self.current_position = 0
            self.trailing_stop_level = None
            self.next_partial_target = None
            self.trade_id = None
            self.entry_price = None
            self.partial_exit_done = False
            self.initial_sl_price = None
            
            if self.active_trade:
                self.active_trade["exit_time"] = format_time(current_time_ms)
                self.active_trade["exit_rsi"] = current_rsi
                self.active_trade["exit_price"] = price
                
                # Annotate Status
                if reason.startswith("Fixed SL"):
                     status_note = "FIXED SL"
                elif reason.startswith("Trailing Stop"):
                     status_note = "TRAIL SL"
                elif self.active_trade.get('partial_exit_done') or self.partial_exit_done:
                     status_note = "CLOSED (P)"
                else:
                     status_note = "CLOSED"

                # Calculate Points (Short: Entry - Exit)
                entry = float(self.active_trade['entry_price'])
                points = entry - price

                self.active_trade["points"] = points
                self.active_trade["status"] = status_note
                self.trades.append(self.active_trade)
                self.active_trade = None

        # PERSIST TO DISK
        self._save_to_disk()

    def _save_to_disk(self):
        """Save current trade flags to disk for persistence across restarts."""
        if self._suppress_persistence:
            return

        if self.current_position == 0:
            self.clear_state()
            return

        extra = {
            "partial_exit_done": self.partial_exit_done,
            "next_partial_target": self.next_partial_target,
            "last_long_entry_time": self.last_long_entry_time,
            "last_long_duration": self.last_long_duration
        }
        self.save_state(extra_data=extra)

    def _load_from_disk(self) -> bool:
        """
        Attempt to restore trade flags from disk.
        Returns True if state was successfully restored.
        """
        state = self.load_state()
        if not state:
            return False
            
        self.partial_exit_done = state.get("partial_exit_done", False)
        self.next_partial_target = state.get("next_partial_target")
        self.last_long_entry_time = state.get("last_long_entry_time")
        self.last_long_duration = state.get("last_long_duration", 0.0)
        
        logger.info(f"Successfully restored trade state from disk for {self.symbol}: Partial={self.partial_exit_done}")
        return True

    def set_position(self, position: int):
        """Force-set internal position state."""
        self.current_position = position

    def reconcile_position(self, size: float, entry_price: float, current_price: float = None, live_pos_data: Optional[Dict] = None) -> tuple[Optional[str], str]:
        """Reconcile internal state with actual exchange position."""
        import time
        import datetime
        
        def format_time_ms(ts_ms):
            return datetime.datetime.fromtimestamp(ts_ms/1000).strftime('%d-%m-%y %H:%M')

        expected_pos = 0
        if size > 0: expected_pos = 1
        elif size < 0: expected_pos = -1
        
        price_changed = self.entry_price is not None and abs(self.entry_price - entry_price) > 0.0001
        
        action = None
        reason = ""

        if self.current_position != expected_pos or price_changed:
            if self.current_position != expected_pos:
                logger.warning(f"Reconciling: Internal {self.current_position} -> Exchange {expected_pos} (Size: {size})")
            if price_changed:
                logger.warning(f"Reconciling Entry Price: Internal {self.entry_price} -> Exchange {entry_price}")
            
            old_position = self.current_position
            
            # Cold Start / Re-syncing existing position
            if self.current_position == 0 and expected_pos != 0:
                found = self._load_from_disk()
                if found:
                    logger.info("Cold Start: Re-synced with existing position using persistent state.")
                else:
                    logger.info("Cold Start: Re-synced with existing position. No persistent state found.")
            
            truly_new_position = (self.current_position != 0 and self.current_position != expected_pos)
            self.current_position = expected_pos
            self.entry_price = entry_price
            
            if truly_new_position:
                # Flipped position
                self.partial_exit_done = False
                self.initial_sl_price = None
                clear_strategy_state(self.symbol, "double_dip_rsi")
                
            if expected_pos == 0:
                # Exchange stops close longs here, so the short filter needs the duration too
                if old_position == 1 and self.last_long_entry_time:
                    self.last_long_duration = time.time() * 1000 - self.last_long_entry_time
                    self.last_long_entry_time = None

                if self.active_trade:
                    action = "EXIT_LONG" if old_position == 1 else "EXIT_SHORT"
                    reason = "External Exit (Stop-Loss or Manual)"
                    
                    self.active_trade["exit_time"] = format_time_ms(time.time() * 1000) + " (Rec)"
                    self.active_trade["status"] = "CLOSED"
                    self.trades.append(self.active_trade)
                    self.active_trade = None
                    logger.info(f"Closed active trade during reconciliation: {reason}")
                
                # Clear mismatch
                self.entry_price = None
                self.trailing_stop_level = None
                self.next_partial_target = None
                self.partial_exit_done = False
                self.trade_id = None
                self.initial_sl_price = None
                clear_strategy_state(self.symbol, "double_dip_rsi")
        
        # Ensure active_trade is populated if we have an open position, even if already in sync (e.g. cold start)
        if expected_pos != 0 and not self.active_trade:
            side = "LONG" if expected_pos == 1 else "SHORT"
            self.active_trade = {
                "type": side,
                "entry_time": format_time_ms(time.time() * 1000) + " (Rec)",
                "entry_rsi": 0.0,
                "entry_price": entry_price,
                "exit_time": None,
                "exit_rsi": None,
                "exit_price": None,
                "status": "OPEN",
                "partial_exit_done": self.partial_exit_done
            }
            logger.info(f"Created reconciled active trade for {side} at {entry_price}")

        # PERSIST TO DISK (Ensure Cold Start state is saved)
        if self.current_position != 0:
            self._save_to_disk()
            
        return action, reason

    def run_backtest(self, df: pd.DataFrame):
        """Run backtest on historical data."""
        # The runner calls this every cycle as warmup, so simulated trades must not touch the
        # live state file or the live values the runner does not restore itself.
        live = {k: getattr(self, k) for k in ("_suppress_persistence", "_closed_ts", "_held_ts", "last_long_entry_time", "milestone_hit")}
        live_long_duration = self.last_long_duration
        self._suppress_persistence = True
        try:
            self._simulate(df)
        finally:
            for name, value in live.items():
                setattr(self, name, value)
            # After a restart only the history knows how long the last long was
            self.last_long_duration = live_long_duration or self.last_long_duration
        logger.info(f"Backtest complete. Trades: {len(self.trades)}")

    def _simulate(self, df: pd.DataFrame):
        """Replay candles as live sees them: stops and targets inside a candle, RSI at its close."""
        self.trades = []
        self.active_trade = None
        self.current_position = 0
        self.entry_price = None
        self.trailing_stop_level = None
        self.initial_sl_price = None
        self.partial_exit_done = False
        self.last_long_entry_time = None
        self.last_long_duration = 0.0
        self._closed_ts = None
        self._held_ts = None

        if df.empty:
            return

        df = self.calculate_indicators(df)
        cols = ["time", "open", "high", "low", "close", "rsi", "atr"]
        # Heikin Ashi frames keep the market prices in raw_* columns
        bars = df[cols].assign(
            **{f"raw_{c}": df[f"raw_{c}"] if f"raw_{c}" in df.columns else df[c] for c in ("open", "high", "low", "close")}
        ).to_dict("records")

        for i in range(max(self.rsi_period, self.atr_length) + 1, len(bars)):
            closed, bar = bars[i - 1], bars[i]
            time_ms = bar["time"] * 1000.0
            if self.current_position != 0:
                self._exit_inside_bar(bar, closed)

            self.last_atr = bar["atr"]
            self._closed_ts = bar["time"]
            if self.current_position != 0:
                self._held_ts = self._closed_ts
            action, reason = self._closed_candle_action(closed["rsi"], bar["rsi"])
            if action:
                if action.startswith("ENTRY"):
                    self.trailing_stop_level = None
                    self.reset_milestones()
                self.update_position_state(action, time_ms, bar["rsi"], bar["raw_close"], reason=reason)

    def _exit_inside_bar(self, bar: dict, closed: dict):
        """Stops and targets that trigger while `bar` forms, with levels from the `closed` bar before it.

        Trigger prices match live: the trail and partial look at the strategy candles, the exchange
        stop and the milestone at market prices. Fills are always market prices.

        shortcut: trail, partial and milestone fill at their level, while live reacts up to 10 minutes
        later. Replay 1-minute candles if results hinge on that.
        """
        side = self.current_position
        time_ms, rsi = bar["time"] * 1000.0, bar["rsi"]
        against, towards = ("low", "high") if side == 1 else ("high", "low")
        self._update_trail(closed["close"], closed["atr"])
        trail, stop = self.trailing_stop_level, self.initial_sl_price

        def beyond(price: float, level: float) -> bool:
            return side * price >= side * level

        # A candle that opens past a level fills at the open. Worst case first: stops before targets.
        hits = []
        if stop is not None and beyond(stop, bar[f"raw_{against}"]):
            hits.append((bar["raw_open"] if beyond(stop, bar["raw_open"]) else stop, "Fixed SL Hit"))
        if beyond(trail, bar[against]):
            at_open = beyond(trail, bar["open"]) or beyond(trail, bar["raw_open"])
            hits.append((bar["raw_open"] if at_open else trail, "Trailing Stop Hit"))
        if hits:
            fill, reason = max(hits, key=lambda hit: side * hit[0])  # price reaches the nearer one first
            self.update_position_state("EXIT_LONG" if side == 1 else "EXIT_SHORT", time_ms, rsi, fill, reason)
            return

        if self.enable_partial_tp and not self.partial_exit_done:
            target = self.entry_price + side * closed["atr"] * self.atr_mult_tp
            if beyond(bar[towards], target):
                at_open = beyond(bar["open"], target) or beyond(bar["raw_open"], target)
                action = "EXIT_LONG_PARTIAL" if side == 1 else "EXIT_SHORT_PARTIAL"
                self.update_position_state(action, time_ms, rsi, bar["raw_open"] if at_open else target, "Partial TP Hit")

        action, reason = self.check_profit_milestones(bar[f"raw_{towards}"])
        if action:
            pnl_pct = self.profit_milestones[0]["pnl_pct"]
            target = self.entry_price * (1 + side * pnl_pct / 100 / self.leverage)
            fill = bar["raw_open"] if beyond(bar["raw_open"], target) else target
            self.handle_milestone_state(reason, fill, time_ms)
