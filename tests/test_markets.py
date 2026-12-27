import unittest

from server.markets import MARKETS, get_payment_markets, get_market_plan_price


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

    def test_mtn_platform_migration_markets_are_explicitly_blocked(self):
        result = get_payment_markets()
        markets = {m["country_code"]: m for m in result["markets"]}
        self.assertEqual(markets["NG"]["provider_status"]["mtn_momo"], "platform_migration_in_progress")
        self.assertEqual(markets["SS"]["provider_status"]["mtn_momo"], "platform_migration_in_progress")
        self.assertEqual(markets["CM"]["provider_status"]["mtn_momo"], "platform_live")

    def test_catalog_does_not_enable_real_payments(self):
        result = get_payment_markets()
        self.assertFalse(result["real_payments_enabled"])
        self.assertTrue(all(
            market["integration_status"]
            == "pending_official_credentials_and_validation"
            for market in result["markets"]
        ))

    def test_cfa_markets_use_existing_plan_prices_without_currency_conversion(self):
        xaf = get_market_plan_price("CM", "30j_350")
        xof = get_market_plan_price("SN", "30j_350")
        self.assertEqual((xaf["currency"], xaf["amount"]), ("XAF", 350))
        self.assertEqual((xof["currency"], xof["amount"]), ("XOF", 350))

    def test_other_currencies_do_not_receive_invented_prices(self):
        for code in ("NG", "GH", "ZA", "RW", "ZM", "SS", "LR", "GN", "BW", "MG", "SL"):
            quote = get_market_plan_price(code, "30j_350")
            self.assertIsNone(quote["amount"])
            self.assertEqual(quote["price_status"], "local_price_required")

    def test_unknown_market_is_rejected(self):
        with self.assertRaises(ValueError):
            get_market_plan_price("XX", "30j_350")

    def test_unknown_plan_is_rejected_for_configured_market(self):
        with self.assertRaises(ValueError):
            get_market_plan_price("CM", "unknown")

    def test_unknown_plan_is_also_rejected_for_unpriced_market(self):
        with self.assertRaises(ValueError):
            get_market_plan_price("NG", "unknown")


if __name__ == "__main__":
    unittest.main()
