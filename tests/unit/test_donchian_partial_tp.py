"""Live partial TP must trigger on the raw market price, not the smoothed Heikin Ashi close."""

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

CFG = {
    "enter_period": 3,
    "exit_period": 3,
    "atr_period": 3,
    "ema_length": 3,
    "enable_partial_tp": True,
    "atr_mult_tp": 6.0,
}


@pytest.fixture
def strategy():
    fake = SimpleNamespace(
        settings={"strategies": {"donchian_channel": CFG}},
        risk_management=SimpleNamespace(enable_profit_milestones=False, profit_milestones=[]),
    )
    with patch("strategies.donchian_strategy.get_config", return_value=fake), patch(
        "strategies.base_strategy.get_config", return_value=fake
    ):
        from strategies.donchian_strategy import DonchianChannelStrategy

        s = DonchianChannelStrategy(symbol="TESTPTPUSD")
    s.timeframe = "1h"
    s._suppress_persistence = True
    s.current_position = 1
    s.entry_price = 100.0
    s.tp_level = 110.0
    s.trailing_stop_level = None
    s.partial_exit_done = False
    s.last_action_candle_ts = None
    return s


def make_df(last_ha_close: float, last_raw_close: float) -> pd.DataFrame:
    n = 10
    t0 = 1_700_000_000 - (1_700_000_000 % 3600)
    df = pd.DataFrame(
        {
            "time": [t0 + i * 3600 for i in range(n)],
            "open": [100.0] * n,
            "high": [101.0] * n,
            "low": [99.0] * n,
            "close": [100.0] * n,
            "raw_close": [100.0] * n,
        }
    )
    df.loc[n - 1, ["close", "raw_close"]] = [last_ha_close, last_raw_close]
    df.loc[n - 1, "high"] = max(101.0, last_raw_close)
    return df


def now_ms(df: pd.DataFrame) -> float:
    return (df["time"].iloc[-1] + 1800) * 1000  # 30 min into the forming candle


def test_partial_fires_when_raw_price_reaches_tp_but_ha_close_does_not(strategy):
    df = make_df(last_ha_close=105.0, last_raw_close=111.0)
    action, _ = strategy.check_signals(df, now_ms(df))
    assert action == "PARTIAL_EXIT"


def test_no_partial_when_raw_price_below_tp(strategy):
    df = make_df(last_ha_close=105.0, last_raw_close=109.0)
    action, _ = strategy.check_signals(df, now_ms(df))
    assert action is None
