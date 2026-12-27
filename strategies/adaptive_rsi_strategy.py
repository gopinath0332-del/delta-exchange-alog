"""RSI reversal whose levels move with the trend. BACKTEST ONLY: not approved for live use.

It is left out of core/runner.py, run_terminal.py and config/settings.yaml on purpose, and
check_signals raises, so no bot can trade it. Rules and evidence: docs/adaptive_rsi_strategy.md.
"""

from datetime import datetime
from typing import Any, List, Optional, Tuple

import numpy as np
import pandas as pd

from strategies.base_strategy import BaseStrategy


class AdaptiveRSIStrategy(BaseStrategy):
    """Buy falls that start to recover, short rises that start to weaken, on standard 4h candles."""

    RSI_LENGTH = ATR_LENGTH = 14
    TREND_EMA_LENGTH = 200
    LEVEL_SHIFT = 10.0  # 30/70/50 move up by this in an uptrend and down in a downtrend
    ATR_MULT_STOP = 3.0
    WARMUP_BARS = 250
    MIN_USD_PER_DAY = 1_000_000.0
    VOLUME_BARS = 120  # 20 days of 4h candles

    def __init__(self, symbol: str, contract_value: float, level_shift: float = LEVEL_SHIFT):
        """
        Args:
            symbol: Delta symbol, for example ``ETHUSD``.
            contract_value: Coins per contract, to turn volume into dollars.
            level_shift: 0 gives fixed 30/70 levels, the comparison version.
        """
        super().__init__(symbol, "adaptive_rsi")
        self.contract_value = contract_value
        self.level_shift = level_shift
        self.timeframe = "4h"
        self.enable_partial_tp = False
        self.enable_profit_milestones = False

    def check_signals(self, *args: Any, **kwargs: Any) -> Tuple[Optional[str], str]:
        """Refuse to run live."""
        raise NotImplementedError("adaptive_rsi is backtest only and not approved for live use")

    def calculate_indicators(self, df: pd.DataFrame) -> pd.DataFrame:
        """RSI, ATR, level shift and signals per candle, each known at that candle's close."""

        def wilder(x: pd.Series) -> pd.Series:
            return x.ewm(alpha=1 / self.RSI_LENGTH, adjust=False).mean()

        close, prev = df["close"].astype(float), df["close"].shift()
        move = close.diff().fillna(0)
        up, down = wilder(move.clip(lower=0)), wilder(-move.clip(upper=0))
        rsi = (100 * up / (up + down).where(up + down > 0)).fillna(50)
        ranges = [df["high"] - df["low"], (df["high"] - prev).abs(), (df["low"] - prev).abs()]
        trend = close.ewm(span=self.TREND_EMA_LENGTH, adjust=False).mean()
        shift = pd.Series(np.where(close > trend, 1.0, -1.0) * self.level_shift, df.index)
        usd_per_day = (df["volume"] * close * self.contract_value).rolling(self.VOLUME_BARS).mean()
        ready = (usd_per_day * 6 >= self.MIN_USD_PER_DAY) & (
            np.arange(len(df)) >= self.WARMUP_BARS - 1
        )
        # The levels jump when the trend flips. RSI must have been past both the old and the new
        # level, or the jump itself would look like a signal.
        was, old = rsi.shift(), shift.shift()
        buy = (was < 30 + np.minimum(old, shift)) & (rsi >= 30 + shift)
        sell = (was > 70 + np.maximum(old, shift)) & (rsi <= 70 + shift)
        return pd.DataFrame(
            {
                "rsi": rsi,
                "atr": wilder(pd.concat(ranges, axis=1).max(axis=1)),
                "middle": 50 + shift,
                "signal": np.where(ready & buy, 1, np.where(ready & sell, -1, 0)),
            }
        )

    def run_backtest(self, df: pd.DataFrame) -> None:
        """Fill ``self.trades``. A position still open at the end is closed at the last price.

        Fills are at the open after the signal candle. Times are the signal candle's open, as in
        the other strategies, so sizing never sees the volume of a candle that is still to come.
        """
        self.trades: List[dict] = []
        if df.empty:
            return
        ind = self.calculate_indicators(df)
        rsi, atr, middle, signal = (ind[k].tolist() for k in ("rsi", "atr", "middle", "signal"))
        opens, highs, lows = (df[k].astype(float).tolist() for k in ("open", "high", "low"))
        times = [datetime.fromtimestamp(t).strftime("%d-%m-%y %H:%M") for t in df["time"]]
        side, trade, stop = 0, {}, 0.0

        def close(i: int, price: float, status: str) -> None:
            self.trades.append(
                {**trade, "exit_time": times[i], "exit_price": price, "status": status}
            )

        for i in range(len(df) - 1):
            if side and (lows[i] <= stop if side > 0 else highs[i] >= stop):
                # A candle that opens past the stop fills at its open, not at the stop.
                fill = min(opens[i], stop) if side > 0 else max(opens[i], stop)
                close(i, fill, "Fixed SL")
                side = 0
            elif side and (rsi[i] - middle[i]) * side >= 0:
                close(i, opens[i + 1], "CLOSED")
                side = 0
            if not side and signal[i]:
                side = signal[i]
                stop = opens[i + 1] - side * self.ATR_MULT_STOP * atr[i]
                trade = {
                    "type": "LONG" if side > 0 else "SHORT",
                    "entry_time": times[i],
                    "entry_price": opens[i + 1],
                    "entry_atr": atr[i],
                    "stop_price": stop,
                }
        if side:
            last = len(df) - 1
            if lows[last] <= stop if side > 0 else highs[last] >= stop:
                fill = min(opens[last], stop) if side > 0 else max(opens[last], stop)
                close(last, fill, "Fixed SL")
            else:
                close(last, float(df["close"].iloc[-1]), "CLOSED")
