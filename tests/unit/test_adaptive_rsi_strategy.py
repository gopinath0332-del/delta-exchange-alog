"""Adaptive RSI: rules on made-up candles, and proof that no bot can start it."""

from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np
import pandas as pd
import pytest

from strategies.adaptive_rsi_strategy import AdaptiveRSIStrategy

ROOT = Path(__file__).parents[2]
CANDLE = 4 * 3600
T0 = 1_700_006_400  # a 4h boundary


@pytest.fixture
def make():
    fake = SimpleNamespace(settings={}, risk_management=None)
    with patch("strategies.base_strategy.get_config", return_value=fake):
        yield lambda **kw: AdaptiveRSIStrategy("ETHUSD", 0.01, **kw)


def candles(n=4000, seed=3, volume=1e9):
    close = 100 * np.exp(np.cumsum(np.random.default_rng(seed).normal(0, 0.012, n)))
    opens = np.r_[100.0, close[:-1]]
    return pd.DataFrame(
        {
            "time": T0 + CANDLE * np.arange(n),
            "open": opens,
            "high": np.maximum(opens, close) * 1.004,
            "low": np.minimum(opens, close) * 0.996,
            "close": close,
            "volume": volume,
        }
    )


def replay(strategy, rows, signals, middles, atr=2.0):
    """Run with hand-made indicators. rows: open, high, low, close, rsi."""
    df = pd.DataFrame(rows, columns=["open", "high", "low", "close", "rsi"]).astype(float)
    df["time"], df["volume"] = T0 + CANDLE * np.arange(len(df)), 1.0
    ind = pd.DataFrame({"rsi": df.rsi, "atr": atr, "middle": middles, "signal": signals})
    with patch.object(strategy, "calculate_indicators", return_value=ind):
        strategy.run_backtest(df)
    return [(t["type"], t["entry_price"], t["exit_price"], t["status"]) for t in strategy.trades]


def test_long_fills_at_next_open_and_leaves_at_the_middle(make):
    rows = [[100, 101, 99, 100, 31], [101, 103, 100, 102, 45], [102, 105, 101, 104, 51]]
    rows += [[105, 106, 104, 105, 55]]
    assert replay(make(), rows, [1, 0, 0, 0], 50) == [("LONG", 101, 105, "CLOSED")]


def test_exit_level_follows_the_current_trend(make):
    rows = [[100, 101, 99, 100, 41], [101, 103, 100, 102, 45], [102, 105, 101, 104, 45]]
    rows += [[103, 106, 102, 105, 45]]
    assert replay(make(), rows, [1, 0, 0, 0], [60, 60, 40, 40]) == [("LONG", 101, 103, "CLOSED")]


@pytest.mark.parametrize("opened, fill", [(100, 106), (109, 109)])
def test_short_stop_and_gap(make, opened, fill):
    rows = [[100, 101, 99, 100, 69], [100, 101, 99, 100, 65], [opened, 110, 99, 108, 65]]
    rows += [[108, 108, 107, 108, 65]]
    assert replay(make(), rows, [-1, 0, 0, 0], 50) == [("SHORT", 100, fill, "Fixed SL")]


def test_stop_in_the_entry_candle_and_open_trade_at_the_end(make):
    rows = [[100, 101, 99, 100, 31], [100, 101, 90, 100, 32], [100, 101, 99, 100, 31]]
    rows += [[100, 102, 99, 101, 32]]
    assert replay(make(), rows, [1, 0, 1, 0], 50) == [
        ("LONG", 100, 94, "Fixed SL"),
        ("LONG", 100, 101, "CLOSED"),
    ]


def test_signals_match_a_slow_loop_and_a_level_jump_is_not_a_signal(make):
    s, df = make(), candles()
    got = s.calculate_indicators(df)
    close, avg, up, down, last, want, jumps = df.close.tolist(), df.close[0], 0.0, 0.0, None, [], 0
    for i, price in enumerate(close):
        step = price - close[i - 1] if i else 0.0
        up, down = up + (max(step, 0) - up) / 14, down + (max(-step, 0) - down) / 14
        avg += (price - avg) * 2 / 201
        rsi, shift = 100 * up / (up + down) if up + down else 50.0, 10 if price > avg else -10
        signal = 0
        if last and i >= s.WARMUP_BARS - 1:
            was, old = last
            if was < 30 + shift <= rsi or was > 70 + shift >= rsi:
                if was < 30 + min(old, shift):
                    signal = 1
                elif was > 70 + max(old, shift):
                    signal = -1
                else:
                    jumps += 1
        want.append(signal)
        last = rsi, shift
    assert got.signal.tolist() == want
    assert want.count(1) > 5 and want.count(-1) > 5 and jumps > 0


def test_future_candles_do_not_change_past_trades(make):
    df, cut = candles(), 3000
    changed = df.copy()
    changed.loc[cut:, ["open", "high", "low", "close"]] *= 1.5
    a, b = make(), make()
    a.run_backtest(df), b.run_backtest(changed)
    early = [
        t
        for t in a.trades
        if pd.to_datetime(t["exit_time"], format="%d-%m-%y %H:%M")
        < pd.Timestamp.fromtimestamp(int(df.time[cut - 1]))
    ]
    assert len(early) > 10 and early == b.trades[: len(early)]


def test_thin_coins_and_short_history_are_skipped(make):
    s = make()
    s.run_backtest(candles(volume=1.0))
    assert s.trades == []
    s.run_backtest(candles(n=249))
    assert s.trades == []


def test_zero_shift_gives_fixed_levels(make):
    assert set(make(level_shift=0).calculate_indicators(candles()).middle) == {50.0}


def test_backtest_only(make):
    with pytest.raises(NotImplementedError):
        make().check_signals(candles(), 0)
    for name in ("core/runner.py", "run_terminal.py", "config/settings.yaml"):
        text = (ROOT / name).read_text(encoding="utf-8").lower()
        assert "adaptive_rsi" not in text and "adaptive-rsi" not in text, name
