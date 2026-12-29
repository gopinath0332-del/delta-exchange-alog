"""Long-only EMA 50/100 cross with an EMA 200 filter and no stop (made for VVVUSD 4h, not live).

Entry: fast EMA crosses above slow EMA and that candle closes above the trend EMA.
Exit:  a candle closes with fast EMA below slow EMA. No stop, target, partial or milestone exit.
"""

from typing import Any, Dict, Optional, Tuple

import pandas as pd

from core.candle_utils import get_closed_candle_index
from core.config import get_config
from core.logger import get_logger
from strategies.base_strategy import BaseStrategy
from strategies.ema_cross_strategy import EMACrossStrategy

logger = get_logger(__name__)


class EMATrendStrategy(EMACrossStrategy):
    """Reuses the position state and reconciliation of EMACrossStrategy, with its own signals."""

    def __init__(self, symbol: str = "VVVUSD"):
        # Not EMACrossStrategy.__init__: it would read the settings of the BTC strategy.
        BaseStrategy.__init__(self, symbol, "ema_trend")
        cfg = get_config().settings.get("strategies", {}).get("ema_trend", {})
        self.fast_ema_length = cfg.get("fast_ema_length", 50)
        self.slow_ema_length = cfg.get("slow_ema_length", 100)
        self.trend_ema_length = cfg.get("trend_ema_length", 200)
        self.enable_profit_milestones = cfg.get("enable_profit_milestones", False)
        self.indicator_label = "EMA"
        self.timeframe = "4h"
        self.last_fast_ema = self.last_slow_ema = self.last_trend_ema = 0.0
        self.last_closed_fast_ema = self.last_closed_slow_ema = 0.0
        self.last_closed_time_str = "-"
        self._signal_candle_ts: Optional[float] = None

    def _update_bars_per_day(self, timeframe: str) -> None:
        """Required by the runner, which stops a strategy that lacks it."""

    def _emas(self, df: pd.DataFrame) -> Tuple[pd.Series, pd.Series, pd.Series]:
        close = df["close"].astype(float)
        lengths = (self.fast_ema_length, self.slow_ema_length, self.trend_ema_length)
        fast, slow, trend = (close.ewm(span=n, adjust=False).mean() for n in lengths)
        return fast, slow, trend

    def check_signals(
        self,
        df: pd.DataFrame,
        current_time_ms: float,
        live_pos_data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[str], str]:
        """Return ENTRY_LONG or EXIT_LONG for the last closed candle, else None."""
        if len(df) < self.trend_ema_length + 2:
            logger.warning(
                "Not enough candles for the trend EMA", symbol=self.symbol, candles=len(df)
            )
            return None, ""

        self.calculate_indicators(df, current_time=current_time_ms / 1000.0)
        fast, slow, trend = self._emas(df)
        self.last_trend_ema = float(trend.iloc[-1])
        i = get_closed_candle_index(df, current_time_ms, self.timeframe)
        ts = float(df["time"].iloc[i])
        values = (
            f"EMA{self.fast_ema_length} {fast.iloc[i]:.4f}, "
            f"EMA{self.slow_ema_length} {slow.iloc[i]:.4f}"
        )

        # The state, not only the cross: a cross missed while the bot was down must still close
        # the position, because there is no stop behind it.
        if self.current_position == 1 and fast.iloc[i] < slow.iloc[i]:
            return "EXIT_LONG", f"Fast EMA below slow EMA: {values}"

        crossed = fast.iloc[i - 1] <= slow.iloc[i - 1] and fast.iloc[i] > slow.iloc[i]
        if self.current_position == 0 and crossed and ts != self.last_action_candle_ts:
            close = float(df["close"].iloc[i])
            if close > trend.iloc[i]:
                self._signal_candle_ts = ts
                return "ENTRY_LONG", (
                    f"Bullish cross above EMA{self.trend_ema_length} {trend.iloc[i]:.4f}: {values}"
                )
            logger.info("Cross below the trend EMA skipped", symbol=self.symbol, close=close)
        return None, ""

    def update_position_state(
        self,
        action: str,
        current_time_ms: float,
        indicators: Any = None,
        price: float = 0.0,
        reason: str = "",
    ) -> None:
        """Runs only after a successful order, so a failed entry is retried on the same candle."""
        super().update_position_state(action, current_time_ms, indicators, price, reason)
        if action == "ENTRY_LONG":
            self.entry_price = price
            self.last_action_candle_ts = self._signal_candle_ts
        self._save_to_disk()

    def reconcile_position(
        self,
        size: float,
        entry_price: float,
        current_price: Optional[float] = None,
        live_pos_data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[str], str]:
        """Follow the exchange position, and keep the saved state current while a trade is open."""
        held = self.current_position
        action, reason = super().reconcile_position(size, entry_price)
        if held and not size and not action:
            # Closed while the bot was down, for example liquidated: journal it and send the alert.
            action = "EXIT_LONG" if held == 1 else "EXIT_SHORT"
            reason = "External Exit while the bot was down (Liquidation or Manual)"
        if size:
            self.entry_price = entry_price
        self._save_to_disk()
        return action, reason

    def _save_to_disk(self) -> None:
        """Trades last months, so the trade id and price extremes must survive a restart."""
        if self.current_position:
            self.save_state()
            return
        acted_on = self.last_action_candle_ts  # still blocks a second entry on the same candle
        self.clear_state()
        self.last_action_candle_ts = acted_on

    def run_backtest(self, df: pd.DataFrame) -> None:
        """Replay history for the dashboard's trade list."""
        self.trades, self.active_trade, self.current_position, self.entry_price = [], None, 0, None
        if df.empty:
            return
        fast, slow, trend = (s.tolist() for s in self._emas(df))
        close, times = df["close"].astype(float).tolist(), df["time"].tolist()
        for i in range(self.trend_ema_length, len(df)):
            self.last_fast_ema, self.last_slow_ema = fast[i], slow[i]
            action = None
            if self.current_position == 1:
                action = "EXIT_LONG" if fast[i] < slow[i] else None
            elif fast[i - 1] <= slow[i - 1] and fast[i] > slow[i] and close[i] > trend[i]:
                action = "ENTRY_LONG"
            if action:
                # The parent's method: a replayed entry must not count as a live one.
                super().update_position_state(action, times[i] * 1000, None, close[i])
