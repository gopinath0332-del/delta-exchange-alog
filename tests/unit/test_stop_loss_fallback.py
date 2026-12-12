"""An entry must never stay open without an exchange stop: retry the bracket, then close at market."""

from unittest.mock import MagicMock, patch

from core.trading import execute_strategy_signal

PRODUCT = {"id": 123, "symbol": "TESTUSD", "contract_value": "1.0", "tick_size": "0.001"}
TRADE_CFG = {"order_size": 1, "leverage": 5, "enabled": True, "base_asset": "TEST", "target_margin": 100.0}


def enter_long(client, notifier):
    client.get_ticker.return_value = {"close": "1.0"}
    client.get_positions.return_value = []
    client.place_order.return_value = {"id": 1, "avg_fill_price": "1.0"}
    with patch("core.trading.get_trade_config", return_value=TRADE_CFG), patch(
        "core.trading.journal_trade"
    ), patch("core.trading.time.sleep"):
        return execute_strategy_signal(
            client=client, notifier=notifier, symbol="TESTUSD", action="ENTRY_LONG",
            price=1.0, market_price=1.0, rsi=None, reason="Breakout", mode="live",
            strategy_name="donchian_channel", enable_partial_tp=True, atr=0.05,
            stop_loss_price=0.95, stop_loss_pct=0.25, product=PRODUCT,
        )


def test_stop_placed_on_second_attempt_keeps_position():
    client, notifier = MagicMock(), MagicMock()
    client.place_bracket_order.side_effect = [Exception("502"), {"id": 9}]

    res = enter_long(client, notifier)

    assert res["success"] is True
    assert client.place_bracket_order.call_count == 2
    assert client.place_order.call_count == 1  # entry only, no emergency close


def test_stop_failing_twice_closes_position_reduce_only():
    client, notifier = MagicMock(), MagicMock()
    client.place_bracket_order.side_effect = Exception("502")

    enter_long(client, notifier)

    assert client.place_order.call_count == 2
    close = client.place_order.call_args.kwargs
    assert close["side"] == "sell"
    assert close["reduce_only"] == "true"
    assert close["size"] == client.place_order.call_args_list[0].kwargs["size"]
    assert "position closed" in notifier.send_error.call_args.args[0]


def test_stop_and_close_both_failing_sends_urgent_alert():
    client, notifier = MagicMock(), MagicMock()
    client.place_bracket_order.side_effect = Exception("502")

    def place_order(**kwargs):
        if kwargs.get("reduce_only") == "true":
            raise Exception("exchange down")
        return {"id": 1, "avg_fill_price": "1.0"}

    client.get_ticker.return_value = {"close": "1.0"}
    client.get_positions.return_value = []
    with patch("core.trading.get_trade_config", return_value=TRADE_CFG), patch(
        "core.trading.journal_trade"
    ), patch("core.trading.time.sleep"):
        client.place_order.side_effect = place_order
        execute_strategy_signal(
            client=client, notifier=notifier, symbol="TESTUSD", action="ENTRY_LONG",
            price=1.0, market_price=1.0, rsi=None, reason="Breakout", mode="live",
            strategy_name="donchian_channel", enable_partial_tp=True, atr=0.05,
            stop_loss_price=0.95, stop_loss_pct=0.25, product=PRODUCT,
        )

    assert notifier.send_error.call_args.args[0].startswith("URGENT")
