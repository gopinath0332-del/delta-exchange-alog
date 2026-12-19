"""Fractional sizing without equity must skip the entry, never trade a default size."""

from unittest.mock import MagicMock, patch

import pytest

from core.trading import execute_strategy_signal

PRODUCT = {"id": 123, "symbol": "TESTUSD", "contract_value": "1.0", "tick_size": "0.001"}
TRADE_CFG = {"order_size": 1, "leverage": 5, "enabled": True, "base_asset": "TEST",
             "target_margin": 100.0, "sizing_method": "fractional", "settlement_asset": "USD"}


def enter(client):
    client.get_ticker.return_value = {"close": "1.0"}
    client.get_positions.return_value = []
    notifier = MagicMock()
    with patch("core.trading.get_trade_config", return_value=TRADE_CFG), \
            patch("core.trading.journal_trade") as mock_journal:
        res = execute_strategy_signal(
            client=client, notifier=notifier, symbol="TESTUSD", action="ENTRY_LONG",
            price=1.0, market_price=1.0, rsi=None, reason="Breakout", mode="live",
            strategy_name="donchian_channel", enable_partial_tp=True, atr=0.05, product=PRODUCT,
        )
    return res, notifier, mock_journal


@pytest.mark.parametrize("wallet", [
    {"result": [{"asset_symbol": "USDT", "balance": "500"}]},  # USD missing
    Exception("wallet api down"),                              # wallet call fails
])
def test_entry_skipped_without_equity(wallet):
    client = MagicMock()
    if isinstance(wallet, Exception):
        client.get_wallet_balance.side_effect = wallet
    else:
        client.get_wallet_balance.return_value = wallet

    res, notifier, mock_journal = enter(client)

    assert res["success"] is False
    client.place_order.assert_not_called()
    mock_journal.assert_not_called()
    assert notifier.send_error.call_args.args[0] == "Entry Skipped: TESTUSD"


def test_entry_placed_when_equity_present():
    client = MagicMock()
    client.get_wallet_balance.return_value = {"result": [{
        "asset_symbol": "USD", "balance": "1000", "available_balance": "700"}]}
    client.place_order.return_value = {"id": 1, "avg_fill_price": "1.0"}

    with patch("core.trading.time.sleep"):
        res, notifier, _ = enter(client)

    assert res["success"] is True
    client.place_order.assert_called_once()
    alert = notifier.send_trade_alert.call_args.kwargs
    assert "Equity=$1000.00" in alert["justification"]  # sizing uses the whole wallet
    assert alert["remaining_margin"] == 700.0  # "Remaining Wallet" shows only free funds
