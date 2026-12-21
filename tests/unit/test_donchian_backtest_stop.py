"""Backtest fixed stop must trigger and fill like the live exchange stop, on raw prices."""

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.candle_transform import apply_heikin_ashi
from backtest.engine import map_ha_trades_to_raw_ohlc

CFG = {
    "enter_period": 3,
    "exit_period": 3,
    "atr_period": 3,
    "ema_length": 3,
    "enable_partial_tp": True,
    "atr_mult_tp": 50.0,  # keep partial TP and trail out of the way
    "atr_mult_trail": 50.0,
    "stop_loss_pct": 0.25,
    "trade_mode": "Long",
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

        s = DonchianChannelStrategy(symbol="TESTSLUSD")
    s.timeframe = "1h"
    s.leverage = 5
    return s


def raw_candles(after_entry: dict) -> pd.DataFrame:
    """Flat bars, a breakout bar closing at 110, then one bar after the entry."""
    bars = [dict(open=100.0, high=101.0, low=99.0, close=100.0)] * 6
    bars += [dict(open=100.0, high=111.0, low=100.0, close=110.0), after_entry]
    t0 = 1_700_000_000 - (1_700_000_000 % 3600)
    df = pd.DataFrame(bars)
    df["time"] = [t0 + i * 3600 for i in range(len(df))]
    return df


def test_entry_fills_at_raw_close_and_gap_stop_fills_at_open(strategy):
    # Stop = 110 * (1 - 0.25 / 5) = 104.5; next bar opens at 100, below the stop.
    raw = raw_candles(dict(open=100.0, high=101.0, low=98.0, close=99.0))
    strategy.run_backtest(apply_heikin_ashi(raw))

    assert len(strategy.trades) == 1
    trade = strategy.trades[0]
    assert trade["entry_price"] == 110.0
    assert trade["status"] == "FIXED SL"
    assert trade["exit_price"] == 100.0  # gapped open, not the 104.5 stop

    mapped = map_ha_trades_to_raw_ohlc([dict(trade)], raw)[0]
    assert mapped["exit_price"] == 100.0  # not moved to the raw close (99)


def test_stop_fills_at_stop_price_when_bar_opens_above_it(strategy):
    raw = raw_candles(dict(open=108.0, high=109.0, low=103.0, close=106.0))
    strategy.run_backtest(apply_heikin_ashi(raw))

    trade = strategy.trades[0]
    assert trade["status"] == "FIXED SL"
    assert trade["exit_price"] == pytest.approx(104.5)


def test_heikin_ashi_low_alone_does_not_trigger_stop(strategy):
    # Raw low 105 stays above the 104.5 stop; the HA low (dragged down by HA open) does not.
    raw = raw_candles(dict(open=109.0, high=112.0, low=105.0, close=111.0))
    ha = apply_heikin_ashi(raw)
    assert ha["low"].iloc[-1] < 104.5
    strategy.run_backtest(ha)

    assert strategy.trades == []
    assert strategy.current_position == 1
