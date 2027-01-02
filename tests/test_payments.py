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
            self.assertIn(provider["api_integration"], ("request_to_pay_and_status_polling_implemented", "awaiting_country_merchant_api_contract"))
            self.assertFalse(provider["enabled"])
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

    def test_mtn_pending_status_does_not_activate_plan(self):
        import uuid
        payment = payments.create_payment_request(
            user_id=self.user["id"], amount=50,
            provider=payments.PaymentProvider.MTN_MOMO.value,
            phone_number="+237600000000", plan_code="24h_50", country_code="CM",
        )
        provider_ref = str(uuid.uuid4())
        with database.get_connection() as db:
            db.execute(
                "UPDATE payments SET provider_reference = ? WHERE transaction_id = ?",
                (provider_ref, payment["reference"]),
            )
            db.commit()
        with patch("server.payments.mtn_momo.get_request_status", return_value={"status": "pending"}):
            result = payments.sync_mtn_payment_status(payment["reference"])
        self.assertEqual(result["status"], "pending")
        self.assertFalse(database.get_user(self.user["id"])["active"])

    def test_verified_mtn_payment_activates_linked_user_once(self):
        import uuid
        provider_ref = str(uuid.uuid4())
        payment = payments.create_payment_request(
            user_id=self.user["id"], amount=50,
            provider=payments.PaymentProvider.MTN_MOMO.value,
            phone_number="+237600000000", plan_code="24h_50", country_code="CM",
        )
        with database.get_connection() as db:
            db.execute(
                "UPDATE payments SET provider_reference = ? WHERE transaction_id = ?",
                (provider_ref, payment["reference"]),
            )
            db.execute(
                "UPDATE users SET public_key = ? WHERE id = ?",
                ("A" * 43 + "=", self.user["id"]),
            )
            db.commit()
        verified = {
            "status": "paid", "amount": "50", "currency": "XAF",
            "external_id": provider_ref,
        }
        with patch("server.payments.mtn_momo.get_request_status", return_value=verified) as status_check:
            result = payments.sync_mtn_payment_status(payment["reference"])
            repeated = payments.sync_mtn_payment_status(payment["reference"])
        self.assertEqual(result["status"], "paid")
        self.assertTrue(result["active"])
        self.assertTrue(database.get_user(self.user["id"])["active"])
        self.assertTrue(repeated["already_processed"])
        status_check.assert_called_once()

    def test_mtn_payment_with_mismatched_amount_is_not_settled(self):
        import uuid
        payment = payments.create_payment_request(
            user_id=self.user["id"], amount=50,
            provider=payments.PaymentProvider.MTN_MOMO.value,
            phone_number="+237600000000", plan_code="24h_50", country_code="CM",
        )
        provider_ref = str(uuid.uuid4())
        with database.get_connection() as db:
            db.execute(
                "UPDATE payments SET provider_reference = ? WHERE transaction_id = ?",
                (provider_ref, payment["reference"]),
            )
            db.commit()
        forged = {
            "status": "paid", "amount": "500", "currency": "XAF",
            "external_id": provider_ref,
        }
        with patch("server.payments.mtn_momo.get_request_status", return_value=forged):
            with self.assertRaises(payments.PaymentError):
                payments.sync_mtn_payment_status(payment["reference"])
        self.assertFalse(database.get_user(self.user["id"])["active"])
        self.assertEqual(payments.get_payment_status(payment["reference"])["status"], "pending")


    def test_verified_mtn_payment_creates_payment_and_activation_notifications(self):
        import uuid
        provider_ref = str(uuid.uuid4())
        payment = payments.create_payment_request(
            user_id=self.user["id"], amount=50,
            provider=payments.PaymentProvider.MTN_MOMO.value,
            phone_number="+237600000000", plan_code="24h_50", country_code="CM",
        )
        with database.get_connection() as db:
            db.execute(
                "UPDATE payments SET provider_reference = ? WHERE transaction_id = ?",
                (provider_ref, payment["reference"]),
            )
            db.execute(
                "UPDATE users SET public_key = ? WHERE id = ?",
                ("N" * 43 + "=", self.user["id"]),
            )
            db.commit()
        verified = {
            "status": "paid", "amount": "50", "currency": "XAF",
            "external_id": provider_ref,
        }
        with patch("server.payments.mtn_momo.get_request_status", return_value=verified):
            payments.sync_mtn_payment_status(payment["reference"])
        events = database.get_user_notifications(self.user["id"])
        self.assertEqual(
            {event["event_type"] for event in events},
            {"payment_confirmed", "plan_activated"},
        )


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


    def test_checkout_creates_test_session_for_350_xaf_plan(self):
        import json
        import os
        import urllib.parse
        from unittest.mock import Mock
        from server import stripe_checkout

        class FakeResponse:
            def __enter__(self):
                return self
            def __exit__(self, *args):
                return False
            def read(self):
                return json.dumps({
                    "id": "cs_test_nexus",
                    "url": "https://checkout.stripe.com/test-session",
                }).encode()

        env = {
            "STRIPE_SECRET_KEY": "sk_test_unit_test",
            "STRIPE_WEBHOOK_SECRET": "whsec_unit_test",
            "STRIPE_SUCCESS_URL": "https://nexus.example/success",
            "STRIPE_CANCEL_URL": "https://nexus.example/cancel",
        }
        with patch.dict(os.environ, env, clear=True), \
             patch.object(stripe_checkout, "get_user", return_value={"id": 7}), \
             patch.object(stripe_checkout, "record_payment") as record, \
             patch.object(stripe_checkout.urllib.request, "urlopen", return_value=FakeResponse()) as opener:
            result = stripe_checkout.create_test_checkout(7, "30j_350")

        self.assertEqual(result["amount"], 350)
        self.assertEqual(result["currency"], "XAF")
        self.assertEqual(result["status"], "pending")
        record.assert_called_once()
        fields = urllib.parse.parse_qs(opener.call_args.args[0].data.decode())
        self.assertEqual(fields["line_items[0][price_data][currency]"], ["xaf"])
        self.assertEqual(fields["line_items[0][price_data][unit_amount]"], ["350"])
