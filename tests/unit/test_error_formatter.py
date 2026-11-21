import unittest
from core.error_formatter import format_exchange_error, format_discord_error_embed


class TestErrorFormatter(unittest.TestCase):

    def test_reduce_only_orders_allowed(self):
        raw = (
            'API request failed: 400 HTTP Error: Bad Request '
            '{"error": {"code":"only_reduce_only_orders_allowed"},"success":false} '
            'for url: https://api.india.delta.exchange/v2/orders'
        )
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Contract in Reduce-Only / Settlement Mode")
        self.assertEqual(info["raw_code"], "only_reduce_only_orders_allowed")
        self.assertIn("NVDABUSD", info["human_action"])

        embed = format_discord_error_embed("Order Failed: NVDAXUSD", raw)
        self.assertIn("Contract in Reduce-Only / Settlement Mode", embed["description"])
        self.assertIn("NVDABUSD", embed["description"])
        self.assertIn("only_reduce_only_orders_allowed", embed["description"])

    def test_insufficient_margin(self):
        raw = 'Failed to place order: {"error": {"code": "insufficient_margin"}}'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Insufficient Margin / Balance")

    def test_unmatched_error(self):
        raw = 'Connection reset by peer'
        info = format_exchange_error(raw)
        self.assertFalse(info["is_matched"])
        self.assertEqual(info["human_title"], "Exchange API Error")


if __name__ == "__main__":
    unittest.main()
