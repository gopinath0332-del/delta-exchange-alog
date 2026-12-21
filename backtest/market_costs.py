"""Funding fees and liquidity limits for backtests.

Funding history comes from Delta's ``FUNDING:<SYMBOL>`` candles, saved as
``<data_root>/delta_funding_1H/<SYMBOL>_funding_1h.csv`` with columns
``time`` (Unix seconds, hourly) and ``funding_rate_pct_8h`` (the 8-hour rate in percent,
as Delta quotes it). Each hour accrues one eighth of that rate on the open notional:
longs pay a positive rate, shorts receive it.
"""

from datetime import datetime
from pathlib import Path
from typing import Dict, Optional

import numpy as np
import pandas as pd

FUNDING_SUBDIR = "delta_funding_1H"


def _time_key(ts: float) -> str:
    """Trade-time key used by the strategy (local time, minute precision)."""
    ts_sec = float(ts) / 1000.0 if float(ts) > 1e10 else float(ts)
    return datetime.fromtimestamp(ts_sec).strftime("%d-%m-%y %H:%M")


class MarketCosts:
    """Per-symbol funding accrual and average dollar volume at each bar."""

    def __init__(
        self,
        funding_times: Optional[np.ndarray] = None,
        funding_rates: Optional[np.ndarray] = None,
        dollar_volume: Optional[Dict[str, float]] = None,
    ):
        """
        Args:
            funding_times: Hourly Unix timestamps (seconds), ascending.
            funding_rates: Funding rate for each hour as a fraction of notional for that hour.
            dollar_volume: Average USD volume per bar, keyed by the strategy's time string.
        """
        self.funding_times = funding_times
        # prefix[k] = funding accrued over the hours before funding_times[k]
        self._prefix = None
        if funding_times is not None and funding_rates is not None and len(funding_times):
            self._prefix = np.concatenate([[0.0], np.cumsum(funding_rates)])
        self.dollar_volume = dollar_volume or {}

    @classmethod
    def build(
        cls,
        symbol: str,
        raw_df: Optional[pd.DataFrame],
        data_root: Optional[str],
        contract_value: float,
        lookback_bars: int = 20,
    ) -> "MarketCosts":
        """Load funding history from ``data_root`` and average dollar volume from ``raw_df``."""
        times = rates = None
        if data_root:
            path = Path(data_root) / FUNDING_SUBDIR / f"{symbol}_funding_1h.csv"
            if path.exists():
                f = pd.read_csv(path).sort_values("time")
                times = f["time"].to_numpy(dtype=float)
                rates = f["funding_rate_pct_8h"].to_numpy(dtype=float) / 100.0 / 8.0

        dollar_volume: Dict[str, float] = {}
        if raw_df is not None and not raw_df.empty and "volume" in raw_df.columns:
            usd = (raw_df["volume"] * raw_df["close"] * contract_value).astype(float)
            avg = usd.rolling(lookback_bars, min_periods=1).mean()
            dollar_volume = {_time_key(t): float(v) for t, v in zip(raw_df["time"], avg)}
        return cls(times, rates, dollar_volume)

    @property
    def has_funding(self) -> bool:
        return self._prefix is not None

    def _accrued(self, ts: float) -> float:
        return float(self._prefix[np.searchsorted(self.funding_times, ts, side="left")])

    def funding_cost(self, side: str, notional: float, dt_entry: datetime, dt_exit: datetime) -> float:
        """Funding paid (positive) or received (negative) while ``notional`` was open.

        shortcut: notional is held at its entry value; mark-to-market notional would track
        price moves. Upgrade if funding becomes a large share of P&L.
        """
        if self._prefix is None or dt_exit <= dt_entry:
            return 0.0
        rate = self._accrued(dt_exit.timestamp()) - self._accrued(dt_entry.timestamp())
        cost = notional * rate
        return cost if side == "LONG" else -cost

    def max_notional(self, entry_time: str, participation: Optional[float]) -> Optional[float]:
        """Largest notional the market can absorb at ``entry_time`` (None = no limit known)."""
        if not participation:
            return None
        avg = self.dollar_volume.get(str(entry_time).split(" (")[0].strip())
        return None if avg is None else avg * participation


def cap_contracts_by_volume(
    size: int,
    price: float,
    contract_value: float,
    max_notional: Optional[float],
    enable_partial_tp: bool,
) -> int:
    """Shrink ``size`` so its notional fits ``max_notional``; 0 means skip the trade.

    Keeps the even-contract rule when partial TP is on (size >= 2 and even).
    """
    if max_notional is None or price <= 0 or contract_value <= 0:
        return size
    fit = int(max_notional / (price * contract_value))
    if fit >= size:
        return size
    if enable_partial_tp:
        fit -= fit % 2
        return fit if fit >= 2 else 0
    return fit if fit >= 1 else 0
