import unittest

from server.markets import MARKETS, get_payment_markets


class PaymentMarketCatalogTests(unittest.TestCase):
    def test_catalog_has_eighteen_distinct_markets(self):
        result = get_payment_markets()
        self.assertEqual(result["market_count"], 18)
        self.assertEqual(len({m["country_code"] for m in MARKETS}), 18)

    def test_operator_coverage_matches_approved_scope(self):
        result = get_payment_markets()
        self.assertEqual(result["provider_market_counts"]["mtn_momo"], 11)
        self.assertEqual(result["provider_market_counts"]["orange_money"], 10)

    def test_only_three_markets_have_both_operators(self):
        both = {
            market["country_code"]
            for market in MARKETS
            if set(market["providers"]) == {"mtn_momo", "orange_money"}
        }
        self.assertEqual(both, {"CM", "CI", "LR"})

    def test_catalog_does_not_enable_real_payments(self):
        result = get_payment_markets()
        self.assertFalse(result["real_payments_enabled"])
        self.assertTrue(all(
            market["integration_status"]
            == "pending_official_credentials_and_validation"
            for market in result["markets"]
        ))


if __name__ == "__main__":
    unittest.main()
