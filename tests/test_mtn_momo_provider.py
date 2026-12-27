import unittest
from unittest.mock import patch

from server.providers import mtn_momo


class MtnMomoConfigurationTests(unittest.TestCase):
    def test_countries_in_migration_are_blocked(self):
        with patch.dict("os.environ", {"NEXUS_MTN_MOMO_ENABLED": "true"}, clear=True):
            with self.assertRaises(mtn_momo.MomoError):
                mtn_momo._settings("NG")
            with self.assertRaises(mtn_momo.MomoError):
                mtn_momo._settings("SS")

    def test_live_market_requires_explicit_enable_and_country_credentials(self):
        env = {
            "NEXUS_MTN_MOMO_ENABLED": "true",
            "MTN_MOMO_CM_USER_ID": "merchant-user",
            "MTN_MOMO_CM_CREDENTIAL_TOKEN": "credential",
            "MTN_MOMO_CM_SUBSCRIPTION_KEY": "subscription",
        }
        with patch.dict("os.environ", env, clear=True):
            code, target, credentials = mtn_momo._settings("cm")
        self.assertEqual((code, target), ("CM", "mtncameroon"))
        self.assertEqual(credentials["user_id"], "merchant-user")

    def test_missing_credentials_fail_closed(self):
        with patch.dict("os.environ", {"NEXUS_MTN_MOMO_ENABLED": "true"}, clear=True):
            with self.assertRaises(mtn_momo.MomoError):
                mtn_momo._settings("CM")

    def test_unknown_market_is_rejected(self):
        with patch.dict("os.environ", {"NEXUS_MTN_MOMO_ENABLED": "true"}, clear=True):
            with self.assertRaises(mtn_momo.MomoError):
                mtn_momo._settings("XX")

    def test_readiness_does_not_expose_secret_values(self):
        env = {
            "NEXUS_MTN_MOMO_ENABLED": "true",
            "MTN_MOMO_CM_USER_ID": "secret-user",
            "MTN_MOMO_CM_CREDENTIAL_TOKEN": "secret-token",
            "MTN_MOMO_CM_SUBSCRIPTION_KEY": "secret-key",
        }
        with patch.dict("os.environ", env, clear=True):
            readiness = mtn_momo.get_readiness()
        self.assertTrue(readiness["CM"]["configured"])
        self.assertNotIn("secret-token", str(readiness))


if __name__ == "__main__":
    unittest.main()
