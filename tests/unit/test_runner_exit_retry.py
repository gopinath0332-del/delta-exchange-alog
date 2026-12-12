"""A failed exit must be retried as a real order next cycle, not as a reconciliation journal entry."""

from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest

from core.runner import run_strategy_terminal


class FakeStrategy:
    """Minimal strategy that is LONG with a pending failed exit."""

    def __init__(self, signal=(None, "")):
        self.current_position = 1
        self.entry_price = 100.0
        self.restored_from_disk = False
        self.pending_exit_action = "EXIT_LONG"
        self.trade_id = "T1"
        self.active_trade = None
        self.trades = []
        self.leverage = 5
        self.last_upper_channel = self.last_lower_channel = self.last_atr = 1.0
        self.signal = signal
        self.state_updates = []

    def _update_bars_per_day(self, timeframe):
        pass

    def run_backtest(self, df):
        pass

    def calculate_indicators(self, df, current_time=None):
        pass

    def reconcile_position(self, size, entry_price, current_price=None, live_pos_data=None):
        return None, ""

    def check_signals(self, df, current_time_ms, live_pos_data=None):
        return self.signal

    def update_position_state(self, action, current_time_ms, indicators=None, price=0.0, reason=""):
        self.state_updates.append(action)


def run_one_cycle(strategy, exec_result):
    client = MagicMock()
    client.get_products.return_value = [{"symbol": "TESTUSD", "id": 123, "tick_size": "0.01"}]
    client.get_positions.return_value = [{"product_id": 123, "size": "2", "entry_price": "100"}]
    client.get_historical_candles.return_value = [
        {"time": 1_700_000_000 + i * 3600, "open": 100.0, "high": 101.0, "low": 99.0, "close": 100.0}
        for i in range(50)
    ]
    config = SimpleNamespace(settings={"strategies": {}}, default_historical_days=1)

    with patch("strategies.donchian_strategy.DonchianChannelStrategy", return_value=strategy), patch(
        "core.runner.get_trade_config", return_value={"enabled": True, "leverage": 5, "order_size": 1, "target_margin": 100.0}
    ), patch("core.runner.execute_strategy_signal", return_value=exec_result) as mock_exec, patch(
        "core.runner.time.sleep", side_effect=KeyboardInterrupt  # stop after the first cycle
    ), patch("socket.create_connection"):
        run_strategy_terminal(
            config=config,
            strategy_name="donchian_channel",
            symbol="TESTUSD",
            mode="live",
            candle_type="standard",
            shared_client=client,
            shared_notifier=MagicMock(),
            prefetched_wallet_balance_str="N/A",
        )
    return mock_exec


def test_retry_places_real_exit_order_and_updates_state():
    strategy = FakeStrategy()
    mock_exec = run_one_cycle(strategy, {"success": True, "execution_price": 99.0})

    mock_exec.assert_called_once()
    kwargs = mock_exec.call_args.kwargs
    assert kwargs["action"] == "EXIT_LONG"
    assert not kwargs.get("is_reconciliation", False)
    assert kwargs["reason"].startswith("[RETRY]")
    assert strategy.state_updates == ["EXIT_LONG"]
    assert strategy.pending_exit_action is None


def test_failed_retry_is_stored_again():
    strategy = FakeStrategy()
    run_one_cycle(strategy, {"success": False, "error": "timeout"})

    assert strategy.state_updates == []
    assert strategy.pending_exit_action == "EXIT_LONG"


@pytest.mark.parametrize("signal", [("PARTIAL_EXIT", "Partial TP Hit")])
def test_pending_full_exit_beats_partial_signal(signal):
    strategy = FakeStrategy(signal=signal)
    mock_exec = run_one_cycle(strategy, {"success": True, "execution_price": 99.0})

    assert mock_exec.call_args.kwargs["action"] == "EXIT_LONG"
