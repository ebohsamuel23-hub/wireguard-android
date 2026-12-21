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
        for name in ("mtn_momo", "orange_money"):
            provider = readiness["providers"][name]
            self.assertFalse(provider["enabled"])
            self.assertEqual(provider["mode"], "disabled")
            self.assertEqual(provider["api_integration"], "not_implemented")
            self.assertEqual(provider["signature_verification"], "not_implemented")
        self.assertFalse(readiness["providers"]["stripe"]["enabled"])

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


class StripeSignatureTests(unittest.TestCase):
    def test_signature_verification_accepts_valid_hmac_and_rejects_forgery(self):
        import hashlib
        import hmac
        import time
        from server.stripe_checkout import _verify_signature, StripeCheckoutError
        payload = b'{"type":"checkout.session.completed"}'
        secret = "whsec_test_example"
        timestamp = int(time.time())
        digest = hmac.new(
            secret.encode(), str(timestamp).encode() + b"." + payload,
            hashlib.sha256,
        ).hexdigest()
        _verify_signature(payload, f"t={timestamp},v1={digest}", secret)
        with self.assertRaises(StripeCheckoutError):
            _verify_signature(payload, f"t={timestamp},v1=invalid", secret)

    def test_live_secret_key_is_rejected(self):
        from server.stripe_checkout import _settings, StripeCheckoutError
        with patch.dict("os.environ", {"STRIPE_SECRET_KEY": "sk_live_not_allowed"}, clear=True):
            with self.assertRaises(StripeCheckoutError):
                _settings()
