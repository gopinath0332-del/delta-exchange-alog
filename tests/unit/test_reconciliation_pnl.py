import sys
from pathlib import Path
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from core.trading import (
    _extract_order_pnl,
    _fetch_reconciliation_exit_details,
    execute_strategy_signal,
)


def test_extract_order_pnl_prefers_realized_pnl():
    assert _extract_order_pnl({"realized_pnl": "-18.45"}) == -18.45
    assert _extract_order_pnl({"meta_data": {"pnl": "-12.5"}}) == -12.5
    assert _extract_order_pnl({"meta_data": {"cashflow": "9.25"}}) == 9.25
    assert _extract_order_pnl({}) is None


def test_fetch_reconciliation_exit_details_picks_latest_matching_side():
    client = MagicMock()
    client.get_order_history.return_value = [
        {
            "id": 1001,
            "side": "buy",  # Entry side, should be ignored when expecting sell
            "size": 50,
            "unfilled_size": 0,
            "avg_fill_price": "1.00",
            "realized_pnl": "0",
            "updated_at": "2026-12-06T10:00:00Z",
        },
        {
            "id": 1002,
            "side": "sell",
            "size": 50,
            "unfilled_size": 0,
            "avg_fill_price": "0.95",
            "realized_pnl": "-25.10",
            "paid_commission": "-0.25",
            "updated_at": "2026-12-06T11:00:00Z",
        },
    ]

    pnl, fill_price, fees, order_id = _fetch_reconciliation_exit_details(
        client=client, product_id=123, expected_side="sell"
    )
    assert pnl == -25.10
    assert fill_price == 0.95
    assert fees == 0.25
    assert order_id == 1002


def test_execute_strategy_signal_reconciliation_journals_exchange_sl_pnl():
    client = MagicMock()
    client.get_products.return_value = [
        {
            "id": 123,
            "symbol": "TESTUSD",
            "contract_value": "1.0",
            "tick_size": "0.001",
            "settling_asset": {"symbol": "USD"},
        }
    ]
    client.get_positions.return_value = []
    client.get_wallet_balance.return_value = {
        "result": [{"asset_symbol": "USD", "balance": "974.90"}]
    }
    client.get_order_history.return_value = [
        {
            "id": 777,
            "side": "sell",
            "size": 50,
            "unfilled_size": 0,
            "avg_fill_price": "0.95",
            "realized_pnl": "-25.10",
            "paid_commission": "0.25",
            "updated_at": "2026-12-06T11:00:00Z",
        }
    ]

    notifier = MagicMock()

    with patch("core.trading.get_product_metadata", return_value={
        "id": 123, "contract_value": 1.0, "tick_size": "0.001", "settling_asset_symbol": "USD"
    }), patch("core.trading.journal_trade") as mock_journal, patch("core.config.get_config") as mock_cfg:
        mock_cfg.return_value.settings = {"risk_management": {"settlement_asset": "USD"}}
        mock_cfg.return_value.trading_mode = "live"

        res = execute_strategy_signal(
            client=client,
            notifier=notifier,
            symbol="TESTUSD",
            action="EXIT_LONG",
            price=0.96,
            rsi=None,
            market_price=0.96,
            reason="Exchange flat (bracket SL hit)",
            mode="live",
            strategy_name="donchian_channel",
            is_reconciliation=True,
            trade_id="TESTUSD_trade_1",
            entry_price=1.00,
        )

    assert res["success"] is True
    assert res["execution_price"] == 0.95
    assert res["order_id"] == 777
    mock_journal.assert_called_once()
    kwargs = mock_journal.call_args.kwargs
    assert kwargs["pnl"] == -25.10
    assert kwargs["trading_fees"] == 0.25
    assert kwargs["exit_price"] == 0.95
    assert kwargs["entry_price"] == 1.00
    assert kwargs["order_id"] == 777


def test_execute_strategy_signal_uses_cached_product_without_fetching():
    client = MagicMock()
    client.get_positions.return_value = []
    client.get_wallet_balance.return_value = {"result": []}
    client.get_order_history.return_value = []
    product = {"id": 123, "symbol": "TESTUSD", "contract_value": "1.0", "tick_size": "0.001"}

    with patch("core.trading.journal_trade") as mock_journal, patch("core.config.get_config"):
        res = execute_strategy_signal(
            client=client,
            notifier=MagicMock(),
            symbol="TESTUSD",
            action="EXIT_LONG",
            price=0.96,
            rsi=None,
            market_price=0.96,
            reason="Exchange flat",
            mode="live",
            strategy_name="donchian_channel",
            is_reconciliation=True,
            trade_id="TESTUSD_trade_1",
            product=product,
        )

    assert res["success"] is True
    client.get_products.assert_not_called()
    assert mock_journal.call_args.kwargs["product_id"] == 123


def _entry_with(client, product=None):
    trade_cfg = {"order_size": 1, "leverage": 5, "enabled": True, "base_asset": "TEST",
                 "target_margin": 100.0}
    with patch("core.trading.get_trade_config", return_value=trade_cfg), \
            patch("core.trading.journal_trade") as mock_journal:
        res = execute_strategy_signal(
            client=client, notifier=MagicMock(), symbol="TESTUSD", action="ENTRY_LONG",
            price=1.0, market_price=1.0, rsi=None, reason="Breakout", mode="live",
            strategy_name="donchian_channel", atr=0.05, product=product,
        )
    return res, mock_journal


def test_entry_reports_failure_when_position_check_fails():
    client = MagicMock()
    client.get_ticker.return_value = {"close": "1.0"}
    client.get_positions.side_effect = Exception("api down")
    product = {"id": 123, "symbol": "TESTUSD", "contract_value": "1.0", "tick_size": "0.001"}

    res, mock_journal = _entry_with(client, product)

    assert res["success"] is False
    client.place_order.assert_not_called()
    mock_journal.assert_not_called()


def test_entry_reports_failure_when_product_missing():
    client = MagicMock()
    client.get_products.return_value = []

    res, _ = _entry_with(client)

    assert res["success"] is False
    client.place_order.assert_not_called()


def test_fetch_reconciliation_exit_details_omits_start_time_and_caps_page():
    client = MagicMock()
    client.get_order_history.return_value = []

    _fetch_reconciliation_exit_details(client=client, product_id=84926, expected_side="buy")

    client.get_order_history.assert_called_once_with(
        state="closed",
        product_id=84926,
        page_size=20,
        max_pages=1,
    )
