import unittest
from core.error_formatter import (
    format_exchange_error,
    format_discord_error_embed,
    clean_technical_noise,
)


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
        self.assertNotIn("https://api.india.delta.exchange", embed["description"])
        self.assertNotIn('{"error"', embed["description"])

    def test_insufficient_margin(self):
        raw = 'Failed to place order: 400 HTTP Error: {"error": {"code": "insufficient_margin"}}'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Insufficient Margin / Balance")
        self.assertEqual(info["raw_code"], "insufficient_margin")

        embed = format_discord_error_embed("Order Failed: BTCUSD", raw)
        self.assertIn("Insufficient Margin / Balance", embed["description"])
        self.assertNotIn('{"error"', embed["description"])

    def test_rate_limit(self):
        raw = 'Rate limit exceeded: 429 HTTP Error: Too Many Requests'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "API Rate Limit Exceeded")

    def test_network_timeout(self):
        raw = 'HTTPSConnectionPool(host="api.india.delta.exchange", port=443): Read timed out.'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Network Connection Timeout")

    def test_server_error_500(self):
        raw = 'API request failed: 502 HTTP Error: Bad Gateway for url: https://api.india.delta.exchange/v2/orders'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Delta Exchange Server Downtime")

    def test_stop_loss_failed(self):
        raw = 'Could not place bracket SL at 120.5: bracket order placement failed'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Stop-Loss / Bracket Order Failed")

    def test_unmatched_fallback_error(self):
        raw = (
            'API request failed: 400 HTTP Error: Bad Request '
            '{"error": {"code":"some_unusual_matching_engine_error"},"success":false} '
            'for url: https://api.india.delta.exchange/v2/orders'
        )
        info = format_exchange_error(raw)
        self.assertEqual(info["human_title"], "Order / Request Rejected")
        self.assertEqual(info["raw_code"], "some_unusual_matching_engine_error")
        embed = format_discord_error_embed("Order Failed: XYZUSD", raw)
        # Should not leak ugly JSON or URLs
        self.assertNotIn("https://", embed["description"])
        self.assertNotIn('{"error"', embed["description"])
        self.assertIn("logs/trading.log", embed["description"])

    def test_market_disrupted(self):
        raw = 'Failed to place order: API request failed: 400 HTTP Error: Bad Request {"error":{"code":"market_disrupted_cancel_only_mode"},"success":false}'
        info = format_exchange_error(raw)
        self.assertTrue(info["is_matched"])
        self.assertEqual(info["human_title"], "Exchange Disruption (Cancel-Only Mode)")
        self.assertEqual(info["raw_code"], "market_disrupted_cancel_only_mode")

    def test_clean_technical_noise(self):
        raw = 'API request failed: 400 HTTP Error: Bad Request {"error": {"code": "invalid_tick_size", "message": "Price must be multiple of tick"}} for url: https://api.delta.exchange'
        cleaned = clean_technical_noise(raw)
        self.assertNotIn("https://", cleaned)
        self.assertNotIn("Bad Request", cleaned)
        self.assertIn("Price must be multiple of tick", cleaned)


if __name__ == "__main__":
    unittest.main()
