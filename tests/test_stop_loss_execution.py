"""
Verification script for stop-loss order placement logic.
"""

import unittest
from unittest.mock import MagicMock, patch
from core.trading import execute_strategy_signal

class TestStopLossExecution(unittest.TestCase):
    def setUp(self):
        self.mock_client = MagicMock()
        self.mock_notifier = MagicMock()
        
        # Setup Mock Product
        self.mock_client.get_products.return_value = [
            {
                "id": 123,
                "symbol": "RIVERUSD",
                "contract_value": 1.0,
                "tick_size": "0.001",
                "settling_asset": {"symbol": "USD"}
            }
        ]
        
        # Setup Mock Wallet
        self.mock_client.get_wallet_balance.return_value = {
            "result": [
                {"asset_symbol": "USD", "available_balance": "1000"}
            ]
        }
        
        # Default: No positions found
        self.mock_client.get_positions.return_value = []

        # Patch environment variables
        self.env_patcher = patch.dict('os.environ', {
            'ENABLE_ORDER_PLACEMENT': 'true',
            'ENABLE_ORDER_PLACEMENT_RIVER': 'true',
            'TARGET_MARGIN_RIVER': '50',
            'LEVERAGE_RIVER': '5',
        })
        self.env_patcher.start()

    def tearDown(self):
        self.env_patcher.stop()

    def test_bracket_stop_loss_placement(self):
        print("\nTesting Bracket Stop Loss Placement...")
        
        # Mock Place Order Response
        self.mock_client.place_order.return_value = {
            "id": "ORDER123",
            "avg_fill_price": "30.0"
        }
        
        # Call execute_strategy_signal with a stop_loss_price
        result = execute_strategy_signal(
            client=self.mock_client,
            notifier=self.mock_notifier,
            symbol="RIVERUSD",
            action="ENTRY_LONG",
            price=30.0,
            market_price=30.0,
            rsi=50.0,
            reason="Test SL",
            mode="live",
            strategy_name="donchian_channel",
            stop_loss_price=27.0  # 10% below entry
        )
        
        # Verify Place Order was called
        self.mock_client.place_order.assert_called()
        
        # Verify place_bracket_order was called with correct arguments
        self.mock_client.place_bracket_order.assert_called_with(
            product_id=123,
            product_symbol="RIVERUSD",
            stop_price="27.000",  # Formatted to 3 decimals based on tick_size 0.001
            stop_order_type="market_order"
        )
        
        self.assertTrue(result['success'])
        print("Bracket Stop Loss Placement Verified successfully.")

    def test_bracket_sl_uses_stop_loss_pct_anchored_to_fill_price(self):
        """Reproduces SKYAIUSD 2026-12-10: forming candle (0.04692) != closed HA candle (0.04489)."""
        self.mock_client.get_products.return_value = [
            {
                "id": 133426,
                "symbol": "SKYAIUSD",
                "contract_value": 10.0,
                "tick_size": "0.00001",
                "settling_asset": {"symbol": "USD"},
            }
        ]
        self.mock_client.place_order.return_value = {
            "id": "ORDER_SKYAI",
            "avg_fill_price": "0.04688",
        }

        result = execute_strategy_signal(
            client=self.mock_client,
            notifier=self.mock_notifier,
            symbol="SKYAIUSD",
            action="ENTRY_LONG",
            price=0.04692,          # Forming candle HA close (runner closes.iloc[-1])
            market_price=0.04688,
            rsi=50.0,
            reason="Breakout",
            mode="live",
            strategy_name="donchian_channel",
            stop_loss_price=0.04265,  # Pre-calc from closed HA candle 0.04489
            stop_loss_pct=0.25,       # 25% of margin at 5x -> 5.00% price drop
            entry_price=0.04489,
        )

        self.assertTrue(result["success"])
        # Expected: 0.04688 * (1 - 0.25 / 5) = 0.044536 -> "0.04454"
        self.mock_client.place_bracket_order.assert_called_with(
            product_id=133426,
            product_symbol="SKYAIUSD",
            stop_price="0.04454",
            stop_order_type="market_order",
        )

    def test_bracket_sl_short_uses_stop_loss_pct(self):
        """Short entry bracket SL should be fill_price * (1 + stop_loss_pct / leverage)."""
        self.mock_client.place_order.return_value = {
            "id": "ORDER_SHORT",
            "avg_fill_price": "20.0",
        }

        result = execute_strategy_signal(
            client=self.mock_client,
            notifier=self.mock_notifier,
            symbol="RIVERUSD",
            action="ENTRY_SHORT",
            price=19.2,
            market_price=20.0,
            rsi=50.0,
            reason="Breakdown",
            mode="live",
            strategy_name="donchian_channel",
            stop_loss_price=21.0,
            stop_loss_pct=0.25,
            entry_price=19.5,
        )

        self.assertTrue(result["success"])
        # Expected: 20.0 * (1 + 0.25 / 5) = 21.0 -> "21.000"
        self.mock_client.place_bracket_order.assert_called_with(
            product_id=123,
            product_symbol="RIVERUSD",
            stop_price="21.000",
            stop_order_type="market_order",
        )

    def test_bracket_sl_fallback_anchors_to_entry_price(self):
        """When stop_loss_pct is None, fallback uses entry_price instead of forming candle price."""
        self.mock_client.place_order.return_value = {
            "id": "ORDER_FALLBACK",
            "avg_fill_price": "30.0",
        }

        result = execute_strategy_signal(
            client=self.mock_client,
            notifier=self.mock_notifier,
            symbol="RIVERUSD",
            action="ENTRY_LONG",
            price=32.0,           # Forming candle drifted higher
            market_price=30.0,
            rsi=50.0,
            reason="Test Fallback",
            mode="live",
            strategy_name="donchian_channel",
            stop_loss_price=27.0, # 10% below entry_price=30.0
            entry_price=30.0,
        )

        self.assertTrue(result["success"])
        self.mock_client.place_bracket_order.assert_called_with(
            product_id=123,
            product_symbol="RIVERUSD",
            stop_price="27.000",
            stop_order_type="market_order",
        )

if __name__ == '__main__':
    unittest.main()
