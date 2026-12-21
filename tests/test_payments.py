import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database, payments


class PaymentSafetyTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-payments-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()
        self.user = database.create_user("payclient01", "24h_50")

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_payment_request_stays_pending_and_does_not_activate_user(self):
        payment = payments.create_payment_request(
            user_id=self.user["id"],
            amount=50,
            provider=payments.PaymentProvider.MTN_MOMO.value,
            phone_number="+237600000000",
            plan_code="24h_50",
        )

        self.assertEqual(payment["status"], payments.PaymentStatus.PENDING.value)
        self.assertEqual(
            payments.get_payment_status(payment["reference"])["status"],
            payments.PaymentStatus.PENDING.value,
        )
        self.assertFalse(database.get_user(self.user["id"])["active"])

    def test_readiness_never_enables_real_payments_from_callback_secret_alone(self):
        with patch.dict("os.environ", {
            "MTN_MOMO_CALLBACK_SECRET": "test-secret",
            "ORANGE_MONEY_CALLBACK_SECRET": "test-secret",
        }):
            readiness = payments.get_payment_readiness()

        self.assertFalse(readiness["real_payments_enabled"])
        for provider in readiness["providers"].values():
            self.assertFalse(provider["enabled"])
            self.assertEqual(provider["mode"], "disabled")
            self.assertEqual(provider["api_integration"], "not_implemented")
            self.assertEqual(provider["signature_verification"], "not_implemented")

    def test_wrong_amount_is_rejected(self):
        with self.assertRaises(ValueError):
            payments.create_payment_request(
                user_id=self.user["id"],
                amount=500,
                provider=payments.PaymentProvider.MTN_MOMO.value,
                phone_number="+237600000000",
                plan_code="24h_50",
            )

    def test_manual_confirmation_is_rejected_even_if_caller_claims_verified(self):
        with self.assertRaises(payments.PaymentError):
            payments.confirm_payment("NEXUS-FAKE-REFERENCE", True)

        self.assertFalse(database.get_user(self.user["id"])["active"])

    def test_callback_fails_closed_without_provider_secret(self):
        with patch.dict("os.environ", {}, clear=True):
            with self.assertRaises(payments.PaymentError):
                payments.verify_provider_callback(
                    payments.PaymentProvider.MTN_MOMO.value,
                    {"status": "SUCCESSFUL"},
                    "forged-signature",
                )

    def test_callback_is_not_trusted_until_official_verification_is_implemented(self):
        with patch.dict("os.environ", {"MTN_MOMO_CALLBACK_SECRET": "test-secret"}):
            with self.assertRaises(payments.PaymentError):
                payments.verify_provider_callback(
                    payments.PaymentProvider.MTN_MOMO.value,
                    {"status": "SUCCESSFUL"},
                    "forged-signature",
                )

        self.assertFalse(database.get_user(self.user["id"])["active"])


if __name__ == "__main__":
    unittest.main()
