"""Momentum rotation: hold the strongest coins, re-ranked on a schedule. RESEARCH ONLY, long only.

Not registered in core/runner.py or run_terminal.py, so the live bot cannot start it. It is not a
BaseStrategy: that contract decides one coin at a time, this one compares all coins with each other.

Frames have one row per hour, stamped at the hour's OPEN, and one column per coin. Row ``t`` of every
result uses only candles that had closed by ``t``, so it may be traded at the open of row ``t``.
"""

from typing import List, Sequence, Tuple

import numpy as np
import pandas as pd


def momentum_score(close: pd.DataFrame, lookback_hours: Sequence[int]) -> pd.DataFrame:
    """Average percentage return over the lookbacks; NaN when any needed candle is missing."""
    known = close.shift(1)  # the candle stamped t-1h closes at t
    total = sum(known / known.shift(h) - 1 for h in lookback_hours)
    return total / len(lookback_hours) * 100


def eligibility(
    usd_volume: pd.DataFrame,
    min_dollar_volume_24h: float,
    min_traded_hours_24h: int,
    max_stale_hours: int,
) -> pd.DataFrame:
    """Coins that really trade. Without this, a coin nobody trades scores 0 and tops a falling market."""
    usd = usd_volume.shift(1).fillna(0)
    traded = usd > 0
    return (
        (usd.rolling(24).sum() >= min_dollar_volume_24h)
        & (traded.rolling(24).sum() >= min_traded_hours_24h)
        & (traded.rolling(max_stale_hours).sum() > 0)
    )


def rank_coins(scores: np.ndarray) -> np.ndarray:
    """Column numbers from highest to lowest score; NaN left out, ties keep column order."""
    order = np.argsort(-scores, kind="stable")
    return order[np.isfinite(scores[order])]


def select(ranked: Sequence, held: Sequence, positions: int, exit_rank: int) -> Tuple[List, List]:
    """Return (exits, entries): keep holdings inside the top ``exit_rank``, fill free slots from the top."""
    retained = set(ranked[:exit_rank])
    exits = [c for c in held if c not in retained]
    vacant = positions - (len(held) - len(exits))
    # a coin sold now is outside the top exit_rank, so it must not be bought back in the same step
    entries = [c for c in ranked if c not in held][: max(0, vacant)]
    return exits, entries
