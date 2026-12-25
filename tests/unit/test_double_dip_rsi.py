"""Double-Dip RSI: entry levels and the fixed stop in live state and backtest."""

from types import SimpleNamespace
from unittest.mock import patch

import pandas as pd
import pytest

from backtest.candle_transform import apply_heikin_ashi
from backtest.engine import map_ha_trades_to_raw_ohlc

HOUR_MS = 3_600_000
T0 = 1_700_000_000 - (1_700_000_000 % 3600)


@pytest.fixture
def strategy():
    cfg = {"atr_mult_tp": 500.0, "trail_atr_mult": 500.0, "stop_loss_pct": 0.25}
    fake = SimpleNamespace(
        settings={"strategies": {"double_dip_rsi": cfg}},
        risk_management=SimpleNamespace(enable_profit_milestones=False, profit_milestones=[]),
    )
    with patch("strategies.double_dip_rsi.get_config", return_value=fake), patch(
        "strategies.base_strategy.get_config", return_value=fake
    ), patch("strategies.base_strategy.load_strategy_state", return_value=None), patch(
        "strategies.base_strategy.save_strategy_state"
    ) as save, patch("strategies.base_strategy.clear_strategy_state") as clear, patch(
        "strategies.double_dip_rsi.clear_strategy_state"
    ):
        from strategies.double_dip_rsi import DoubleDipRSIStrategy

        s = DoubleDipRSIStrategy(symbol="TESTDDUSD")
        s.leverage = 5
        s.disk_writes = (save, clear)
        yield s


def candles(entry_close: float, last: dict) -> pd.DataFrame:
    """Flat bars, a jump that crosses the entry level (fill at its raw close), then `last`."""
    return pd.concat([flat_then(entry_close), pd.DataFrame([{**last, "time": T0 + 18 * 3600}])], ignore_index=True)


@pytest.mark.parametrize(
    "prev, rsi, expected",
    [
        (70.0, 70.1, "ENTRY_LONG"),
        (71.0, 75.0, None),  # already above: no new cross
        (60.0, 70.0, None),
        (30.0, 29.9, "ENTRY_SHORT"),
        (29.0, 25.0, None),
        (40.0, 30.0, None),
    ],
)
def test_entry_needs_a_cross(strategy, prev, rsi, expected):
    assert strategy._closed_candle_action(prev, rsi)[0] == expected


def test_level_mode_enters_without_a_cross(strategy):
    strategy.entry_on_cross = False
    assert strategy._closed_candle_action(71.0, 75.0)[0] == "ENTRY_LONG"
    assert strategy._closed_candle_action(29.0, 25.0)[0] == "ENTRY_SHORT"


def flat_then(last_close: float) -> pd.DataFrame:
    """17 alternating bars (RSI near 50), then one closed bar that jumps to last_close."""
    closes = [100.0 + (i % 2) for i in range(17)] + [last_close]
    df = pd.DataFrame([dict(open=c, high=c + 0.1, low=c - 0.1, close=c) for c in closes])
    df["time"] = [T0 + i * 3600 for i in range(len(df))]
    return df


@pytest.mark.parametrize(
    "last_close, action, signal_stop, fill_stop",
    [(120.0, "ENTRY_LONG", 114.0, 190.0), (80.0, "ENTRY_SHORT", 84.0, 210.0)],
)
def test_live_entry_stop_and_no_reentry_until_next_candle(strategy, last_close, action, signal_stop, fill_stop):
    df = flat_then(last_close)
    now = (T0 + 18 * 3600) * 1000.0  # last candle has closed
    assert strategy.check_signals(df, now)[0] == action
    assert strategy.initial_sl_price == pytest.approx(signal_stop)

    strategy.update_position_state(action, now, 50.0, 200.0)
    assert strategy.initial_sl_price == pytest.approx(fill_stop)  # anchored to the real fill

    # Exchange stop fires before the next check: same closed candle, so no new trade
    strategy.reconcile_position(0, 0.0)
    assert strategy.initial_sl_price is None
    strategy.entry_on_cross = False  # even the looser rule must wait
    assert strategy.check_signals(df, now + 600_000)[0] is None

    newer = pd.concat([df, df.tail(1).assign(time=T0 + 18 * 3600)], ignore_index=True)
    assert strategy.check_signals(newer, now + HOUR_MS)[0] == action


@pytest.mark.parametrize(
    "entry_close, last, exit_price",
    [
        # Long fills at 120, stop 114: touched inside the bar, then gapped through
        (120.0, dict(open=119.0, high=119.0, low=112.0, close=116.0), 114.0),
        (120.0, dict(open=110.0, high=111.0, low=109.0, close=111.0), 110.0),
        # Short fills at 80, stop 84
        (80.0, dict(open=81.0, high=88.0, low=81.0, close=84.0), 84.0),
        (80.0, dict(open=90.0, high=91.0, low=89.0, close=89.0), 90.0),
    ],
)
def test_backtest_stop_fill_survives_raw_mapping(strategy, entry_close, last, exit_price):
    raw = candles(entry_close, last)
    strategy.run_backtest(apply_heikin_ashi(raw))

    trade = strategy.trades[0]
    assert (trade["entry_price"], trade["status"]) == (entry_close, "FIXED SL")
    assert trade["exit_price"] == pytest.approx(exit_price)
    assert trade["entry_atr"] > 0  # sizing needs it
    mapped = map_ha_trades_to_raw_ohlc([dict(trade)], raw)[0]
    assert mapped["exit_price"] == pytest.approx(exit_price)


def test_backtest_trail_fills_at_its_level(strategy):
    strategy.trail_atr_mult = 1.0
    raw = candles(120.0, dict(open=120.0, high=120.0, low=114.5, close=119.0))  # above the 114 stop
    strategy.run_backtest(raw)

    atr = strategy.calculate_indicators(raw)["atr"].iloc[17]
    trade = strategy.trades[0]
    assert trade["status"] == "TRAIL SL"
    assert trade["exit_price"] == pytest.approx(120.0 - atr)
    assert map_ha_trades_to_raw_ohlc([dict(trade)], raw)[0]["exit_price"] == pytest.approx(120.0 - atr)


def test_backtest_partial_and_milestone_fill_at_their_levels(strategy):
    strategy.atr_mult_tp = 1.0
    strategy.enable_profit_milestones = True
    strategy.profit_milestones = [{"pnl_pct": 50.0, "exit_pct": 0.5}]
    raw = candles(120.0, dict(open=120.0, high=135.0, low=119.5, close=134.0))
    strategy.run_backtest(raw)

    atr = strategy.calculate_indicators(raw)["atr"].iloc[17]
    assert [t["status"] for t in strategy.trades] == ["PARTIAL", "MILESTONE_1"]
    assert strategy.trades[0]["exit_price"] == pytest.approx(120.0 + atr)
    assert strategy.trades[1]["exit_price"] == pytest.approx(132.0)  # +10% price = +50% margin at 5x
    assert strategy.milestone_hit is False  # simulated milestone must not leak into live state


def test_stop_status_kept_after_partial(strategy):
    strategy.update_position_state("ENTRY_LONG", 0, 75.0, 100.0)
    strategy.update_position_state("EXIT_LONG_PARTIAL", HOUR_MS, 75.0, 110.0)
    strategy.update_position_state("EXIT_LONG", 2 * HOUR_MS, 75.0, 95.0, "Fixed SL Hit")
    assert [t["status"] for t in strategy.trades] == ["PARTIAL", "FIXED SL"]


def test_exchange_stop_out_updates_short_filter(strategy):
    now = 1_700_000_000.0
    strategy.update_position_state("ENTRY_LONG", now * 1000 - HOUR_MS, 75.0, 100.0)
    with patch("time.time", return_value=now):
        action, _ = strategy.reconcile_position(0, 0.0)

    assert action == "EXIT_LONG"
    assert strategy.initial_sl_price is None
    assert strategy.last_long_duration == HOUR_MS
    strategy.require_prev_long_min_duration = True
    assert strategy._closed_candle_action(35.0, 25.0)[0] is None  # 1h long is under the 2 days
    strategy.require_prev_long_min_duration = False
    assert strategy._closed_candle_action(35.0, 25.0)[0] == "ENTRY_SHORT"


def test_backtest_leaves_live_state_alone(strategy):
    strategy.last_long_entry_time, strategy._held_ts, strategy.last_long_duration = 123.0, 456.0, 789.0
    strategy.run_backtest(candles(120.0, dict(open=119.0, high=119.0, low=112.0, close=116.0)))

    assert strategy.trades
    for write in strategy.disk_writes:
        write.assert_not_called()
    assert strategy._suppress_persistence is False
    assert (strategy.last_long_entry_time, strategy._held_ts, strategy.last_long_duration) == (123.0, 456.0, 789.0)
