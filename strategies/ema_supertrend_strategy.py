"""EMA + Supertrend, long and short, no stop. Not live since 2027-01-02 (was ENAUSD 2h and SUIUSD 4h).

Port of pine/crude-oil-mini-EMA-Supertrend.pine with the user's settings (Supertrend 10/13, target 5.5 ATR).
Entry:   on two closed candles in a row the close is beyond EMA 200, Supertrend and EMA 20/50 agree
         with that side, and EMA 200 is not flat.
Exit:    a candle closes beyond EMA 200 against the trade while Supertrend is against it too.
Partial: half closes once at 5.5 ATR from the entry, on the live price.
After a full exit, however it happened, there is no new entry for the rest of that UTC day.
"""

import datetime
import time
from typing import Any, Dict, NamedTuple, Optional, Tuple

import numpy as np
import pandas as pd

from core.candle_utils import get_closed_candle_index
from core.config import get_config
from core.logger import get_logger
from strategies.base_strategy import BaseStrategy
from strategies.ema_cross_strategy import EMACrossStrategy
from strategies.ema_trend_strategy import EMATrendStrategy

logger = get_logger(__name__)

DAY = 86400


class Signals(NamedTuple):
    """One value per candle, each known at that candle's close."""

    enter: np.ndarray  # 1 buy, -1 sell short, 0 nothing
    against: np.ndarray  # the side of the trade to close: 1 long, -1 short, 0 none
    atr: np.ndarray
    fast: np.ndarray
    slow: np.ndarray
    trend: np.ndarray
    supertrend: np.ndarray  # 1 bullish, -1 bearish


def _smooth(values: np.ndarray, alpha: float, n: int) -> np.ndarray:
    """Pine's ta.ema / ta.rma: empty for n-1 candles, then the plain average, then smoothed."""
    out = np.full(len(values), np.nan)
    seeded = np.r_[np.mean(values[:n]), values[n:]]
    out[n - 1 :] = pd.Series(seeded).ewm(alpha=alpha, adjust=False).mean()
    return out


class EMASupertrendStrategy(EMATrendStrategy):
    """Reuses the exchange reconciliation of EMATrendStrategy, with its own signals and state."""

    def __init__(self, symbol: str):
        # Not the parent's __init__: it would read the settings and the saved state of ema_trend.
        BaseStrategy.__init__(self, symbol, "ema_supertrend")
        cfg = get_config().settings.get("strategies", {}).get("ema_supertrend", {})
        self.trend_ema_length = cfg.get("trend_ema_length", 200)
        self.fast_ema_length = cfg.get("fast_ema_length", 20)
        self.slow_ema_length = cfg.get("slow_ema_length", 50)
        self.flat_lookback = cfg.get("flat_lookback", 20)
        self.flat_atr_mult = cfg.get("flat_atr_mult", 0.5)
        self.atr_length = cfg.get("atr_length", 10)
        self.supertrend_factor = cfg.get("supertrend_factor", 13.0)
        self.atr_mult_tp = cfg.get("atr_mult_tp", 5.5)
        self.enable_partial_tp = True  # half, fixed in core/trading.py; also gives even sizes
        self.enable_profit_milestones = cfg.get("enable_profit_milestones", False)
        self.min_candles = self.trend_ema_length + self.flat_lookback + 2
        self.indicator_label = "EMA"
        self.last_fast_ema = self.last_slow_ema = self.last_trend_ema = 0.0
        self.last_closed_fast_ema = self.last_closed_slow_ema = 0.0
        self.last_closed_time_str = "-"
        self.last_supertrend_side = 0
        # The runner protects these two names while it replays history every cycle.
        self.tp_level: Optional[float] = None
        self.partial_exit_done = False
        self.closed_day: Optional[int] = None  # UTC day of the last full exit
        self._load_from_disk()

    # ── Signals ──────────────────────────────────────────────────────────────

    def _supertrend(self, df: pd.DataFrame, atr: np.ndarray) -> np.ndarray:
        """1 bullish, -1 bearish, 0 not ready. As Pine's ta.supertrend."""
        mid = ((df["high"].astype(float) + df["low"].astype(float)) / 2).tolist()
        close, a = df["close"].astype(float).tolist(), (self.supertrend_factor * atr).tolist()
        out, side, up, dn = [0] * len(close), 0, 0.0, 0.0
        for i in range(self.atr_length - 1, len(close)):
            lower, upper = mid[i] - a[i], mid[i] + a[i]
            if side:
                lower = lower if lower > dn or close[i - 1] < dn else dn
                upper = upper if upper < up or close[i - 1] > up else up
                if side < 0:
                    side = 1 if close[i] > upper else -1
                else:
                    side = -1 if close[i] < lower else 1
            else:
                side = -1  # Pine starts in a downtrend
            up, dn, out[i] = upper, lower, side
        return np.array(out)

    def _signals(self, df: pd.DataFrame) -> Signals:
        high, low, close = (df[k].to_numpy(float) for k in ("high", "low", "close"))
        prev = np.r_[np.nan, close[:-1]]
        ranges = np.fmax(high - low, np.fmax(abs(high - prev), abs(low - prev)))
        trend, fast, slow = (
            _smooth(close, 2 / (n + 1), n)
            for n in (self.trend_ema_length, self.fast_ema_length, self.slow_ema_length)
        )
        atr = _smooth(ranges, 1 / self.atr_length, self.atr_length)
        flat_atr = _smooth(ranges, 1 / self.flat_lookback, self.flat_lookback)
        supertrend = self._supertrend(df, atr)
        before = np.r_[np.full(self.flat_lookback, np.nan), trend[: -self.flat_lookback]]
        sloping = np.abs(trend - before) >= self.flat_atr_mult * flat_atr  # False while NaN
        side = np.where(close > trend, 1, np.where(close < trend, -1, 0))
        agree = sloping & (side == supertrend) & (np.sign(fast - slow) == side)
        setup = np.where(agree, side, 0)
        enter = np.where(setup == np.r_[0, setup[:-1]], setup, 0)
        against = np.where(side == supertrend, -side, 0)
        return Signals(enter, against, atr, fast, slow, trend, supertrend)

    def check_signals(
        self,
        df: pd.DataFrame,
        current_time_ms: float,
        live_pos_data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[str], str]:
        """Exit and entry on the last closed candle, the partial on the live price."""
        if len(df) < self.min_candles:
            logger.warning("Not enough candles", symbol=self.symbol, candles=len(df))
            return None, ""

        s = self._signals(df)
        i = get_closed_candle_index(df, current_time_ms, self.timeframe)
        opened = float(df["time"].iloc[i])
        self.last_atr = float(s.atr[i])  # sizes the entry and sets its target
        self.last_fast_ema, self.last_slow_ema = float(s.fast[-1]), float(s.slow[-1])
        self.last_trend_ema, self.last_supertrend_side = float(s.trend[-1]), int(s.supertrend[-1])
        self.last_closed_fast_ema, self.last_closed_slow_ema = float(s.fast[i]), float(s.slow[i])
        self.last_closed_time_str = datetime.datetime.fromtimestamp(opened).strftime("%H:%M")
        close, price = float(df["close"].iloc[i]), float(df["close"].iloc[-1])
        values = (
            f"close {close:.5f}, EMA{self.trend_ema_length} {s.trend[i]:.5f}, "
            f"Supertrend {'up' if s.supertrend[i] > 0 else 'down'}"
        )

        held = self.current_position
        if held:
            if s.against[i] == held:
                return "EXIT_LONG" if held > 0 else "EXIT_SHORT", f"Trend turned: {values}"
            if (
                self.tp_level is not None
                and not self.partial_exit_done
                and held * (price - self.tp_level) >= 0
            ):
                return "PARTIAL_EXIT", f"Target hit: {price:.5f}, level {self.tp_level:.5f}"
            return None, ""

        # Before or on the day of the last exit; otherwise a manual close would be bought back.
        if self.closed_day is not None and opened // DAY <= self.closed_day:
            return None, "No new entry on the day of an exit"
        if s.enter[i]:
            action = "ENTRY_LONG" if s.enter[i] > 0 else "ENTRY_SHORT"
            return action, f"Trend confirmed on two candles: {values}"
        return None, ""

    # ── Position state ───────────────────────────────────────────────────────

    def update_position_state(
        self,
        action: str,
        current_time_ms: float,
        indicators: Any = None,
        price: float = 0.0,
        reason: str = "",
    ) -> None:
        """Runs only after a successful order, so a failed one is tried again next cycle."""
        if action == "PARTIAL_EXIT":
            self.partial_exit_done = True
            if self.active_trade:
                when = datetime.datetime.fromtimestamp(current_time_ms / 1000)
                points = self.current_position * (price - float(self.active_trade["entry_price"]))
                done = dict(exit_time=when.strftime("%d-%m-%y %H:%M"), exit_price=price)
                self.trades.append(
                    {**self.active_trade, **done, "status": "PARTIAL", "points": points}
                )
                self.active_trade["partial_exit"] = True
        else:
            EMACrossStrategy.update_position_state(
                self, action, current_time_ms, indicators, price, reason
            )
            if action.startswith("ENTRY"):
                self.entry_price = price
                self.partial_exit_done = False
                self.tp_level = price + self.current_position * self.atr_mult_tp * self.last_atr
            else:
                self.closed_day = int(current_time_ms // (DAY * 1000))
        self._save_to_disk()

    def reconcile_position(
        self,
        size: float,
        entry_price: float,
        current_price: Optional[float] = None,
        live_pos_data: Optional[Dict[str, Any]] = None,
    ) -> Tuple[Optional[str], str]:
        """Follow the exchange. A close made there (manual, liquidation) blocks the day as well."""
        held = self.current_position
        result = super().reconcile_position(size, entry_price, current_price, live_pos_data)
        if self.current_position != held:
            # The saved target belonged to the old position; an adopted one has no target.
            self.tp_level, self.partial_exit_done = None, False
            if held:
                self.closed_day = int(time.time() // DAY)
            self._save_to_disk()
        return result

    def save_state(self, extra_data: Optional[Dict[str, Any]] = None) -> None:
        """Always with the target, the partial flag and the blocked day."""
        own = {
            "tp_level": self.tp_level,
            "partial_exit_done": self.partial_exit_done,
            "closed_day": self.closed_day,
        }
        super().save_state({**own, **(extra_data or {})})

    def _save_to_disk(self) -> None:
        """While flat only the blocked day is kept, so a restart cannot lift the block."""
        if not self.current_position:
            self.clear_state()
            self.tp_level, self.partial_exit_done = None, False
            if self.closed_day is None:
                return
        self.save_state()

    def _load_from_disk(self) -> bool:
        state = self.load_state()
        self.tp_level = state.get("tp_level")
        self.partial_exit_done = state.get("partial_exit_done", False)
        self.closed_day = state.get("closed_day")
        return bool(state)

    # ── Replay ───────────────────────────────────────────────────────────────

    def run_backtest(self, df: pd.DataFrame) -> None:
        """Replay history for the dashboard's trade list, filling at the next open.

        Uses local values only: the runner calls this every cycle, also during a live trade.
        """
        self.trades, self.active_trade = [], None
        if len(df) < self.min_candles:
            return
        s = self._signals(df)
        opens, high, low = (df[k].astype(float).tolist() for k in ("open", "high", "low"))
        times = df["time"].tolist()
        side, x, target, closed_day = 0, None, 0.0, -1

        def label(i: int) -> str:
            return datetime.datetime.fromtimestamp(times[i]).strftime("%d-%m-%y %H:%M")

        def book(i: int, price: float, status: str) -> None:
            done = dict(
                exit_time=label(i), exit_price=price, points=side * (price - x["entry_price"])
            )
            self.trades.append({**x, **done, "status": status})

        for i in range(self.trend_ema_length, len(df)):
            if (
                side
                and not x["partial_exit"]
                and side * ((high if side > 0 else low)[i] - target) >= 0
            ):
                hit = max(opens[i], target) if side > 0 else min(opens[i], target)
                book(i, hit, "PARTIAL")
                x["partial_exit"] = True
            if i + 1 == len(df):
                break
            if side and s.against[i] == side:
                book(i, opens[i + 1], "CLOSED")
                side, x, closed_day = 0, None, times[i + 1] // DAY
            elif not side and s.enter[i] and times[i] // DAY > closed_day:
                side = int(s.enter[i])
                x = dict(
                    type="LONG" if side > 0 else "SHORT",
                    entry_time=label(i),
                    entry_price=opens[i + 1],
                    entry_atr=float(s.atr[i]),
                    entry_ema=f"{s.fast[i]:.2f}/{s.slow[i]:.2f}",
                    status="OPEN",
                    partial_exit=False,
                )
                target = opens[i + 1] + side * self.atr_mult_tp * s.atr[i]
        self.active_trade = x
