"""Long entry (9), long exit / short entry (9) and short exit (20) each use their own channel."""

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

CFG = {
    "enter_period": 3,
    "exit_period": 3,
    "atr_period": 3,
    "ema_length": 3,
    "enable_partial_tp": False,
    "atr_mult_trail": 50.0,  # keep the trailing stop out of the way
}


def make_strategy(**extra):
    fake = SimpleNamespace(
        settings={"strategies": {"donchian_channel": {**CFG, **extra}}},
        risk_management=SimpleNamespace(enable_profit_milestones=False, profit_milestones=[]),
    )
    with (
        patch("strategies.donchian_strategy.get_config", return_value=fake),
        patch("strategies.base_strategy.get_config", return_value=fake),
    ):
        from strategies.donchian_strategy import DonchianChannelStrategy

        s = DonchianChannelStrategy(symbol="TESTBANDSUSD")
    s.timeframe = "1h"
    s._suppress_persistence = True
    return s


def candles(closes):
    """Highs and lows are 1 away from the close, so a channel is easy to read off."""
    t0 = 1_700_000_000 - (1_700_000_000 % 3600)
    c = pd.Series(closes, dtype=float)
    return pd.DataFrame(
        {
            "time": [t0 + i * 3600 for i in range(len(c))],
            "open": c,
            "high": c + 1,
            "low": c - 1,
            "close": c,
        }
    )


# The last closed candle is the one before the end. Its close of 104 is above the 3-candle high (101)
# and below the 6-candle high (111).
BOUNCE = [110, 110, 110, 100, 100, 100, 104, 104]


def signal(strategy, closes, position):
    strategy.current_position = position
    strategy.entry_price = 105.0 if position else None
    df = candles(closes)
    return strategy.check_signals(df, (df["time"].iloc[-1] + 1800) * 1000)[0]


def test_short_exit_waits_for_its_own_longer_channel():
    assert signal(make_strategy(short_exit_period=6), BOUNCE, -1) is None
    assert signal(make_strategy(short_exit_period=6), BOUNCE[:6] + [112, 112], -1) == "EXIT_SHORT"


def test_long_entry_uses_the_shorter_enter_period():
    assert signal(make_strategy(short_exit_period=6), BOUNCE, 0) == "ENTRY_LONG"


def test_short_exit_defaults_to_enter_period():
    assert signal(make_strategy(), BOUNCE, -1) == "EXIT_SHORT"


@pytest.mark.parametrize("period, exits", [(3, 1), (6, 0)])
def test_backtest_uses_the_same_short_exit(period, exits):
    s = make_strategy(short_exit_period=period, trade_mode="Short")
    # falls below the 3-candle low (short entry), flat, then bounces to 104
    s.run_backtest(candles([120] * 8 + [110, 100, 100, 100, 104]))
    assert len(s.trades) == exits
    assert (s.current_position == 0) == bool(exits)
