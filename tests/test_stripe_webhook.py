import hashlib
import hmac
import json
import os
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database, stripe_checkout


class StripeWebhookIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "stripe-webhook.db"
        self.db_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.db_patch.start()
        database.init_db()
        self.user = database.create_user("stripeclient", "24h_50")
        self.reference = "NEXUS-WEBHOOK-TEST-001"
        database.record_payment(
            user_id=self.user["id"],
            amount=350,
            provider="stripe",
            transaction_id=self.reference,
            payment_status="pending",
            plan_code="30j_350",
        )
        self.secret = "whsec_nexus_webhook_test"
        self.env_patch = patch.dict(os.environ, {
            "STRIPE_SECRET_KEY": "sk_test_nexus",
            "STRIPE_WEBHOOK_SECRET": self.secret,
            "STRIPE_SUCCESS_URL": "https://nexus.example/success",
            "STRIPE_CANCEL_URL": "https://nexus.example/cancel",
        }, clear=True)
        self.env_patch.start()

    def tearDown(self):
        self.env_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def _send_event(self, amount=350, livemode=False, reference=None):
        event = {
            "id": "evt_nexus_test",
            "type": "checkout.session.completed",
            "data": {"object": {
                "id": "cs_test_nexus",
                "livemode": livemode,
                "payment_status": "paid",
                "currency": "xaf",
                "amount_total": amount,
                "metadata": {
                    "reference": reference or self.reference,
                    "user_id": str(self.user["id"]),
                    "plan_code": "30j_350",
                },
            }},
        }
        payload = json.dumps(event).encode()
        timestamp = int(time.time())
        digest = hmac.new(
            self.secret.encode(),
            str(timestamp).encode() + b"." + payload,
            hashlib.sha256,
        ).hexdigest()
        return stripe_checkout.process_verified_webhook(
            payload, f"t={timestamp},v1={digest}"
        )

    def test_verified_test_payment_updates_plan_and_marks_payment_paid(self):
        result = self._send_event()

        self.assertTrue(result["paid"])
        self.assertEqual(result["reference"], self.reference)
        payment = database.get_payments()[0]
        user = database.get_user(self.user["id"])
        self.assertEqual(payment["status"], "paid")
        self.assertEqual(user["plan_id"], "30j_350")
        self.assertEqual(user["quota_bytes"], 1_000_000_000)
        self.assertEqual(user["used_bytes"], 0)
        self.assertFalse(user["active"])
        events = database.get_user_notifications(self.user["id"])
        self.assertEqual(
            {event["event_type"] for event in events},
            {"payment_confirmed", "plan_activated"},
        )

    def test_replayed_paid_event_is_idempotent(self):
        self._send_event()
        result = self._send_event()

        self.assertTrue(result["already_processed"])
        self.assertEqual(len(database.get_payments()), 1)
        self.assertEqual(database.get_payments()[0]["status"], "paid")

    def test_wrong_amount_is_rejected_without_settling_payment(self):
        with self.assertRaises(stripe_checkout.StripeCheckoutError):
            self._send_event(amount=349)

        self.assertEqual(database.get_payments()[0]["status"], "pending")
        self.assertEqual(database.get_user(self.user["id"])["plan_id"], "24h_50")

    def test_live_mode_event_is_rejected(self):
        with self.assertRaises(stripe_checkout.StripeCheckoutError):
            self._send_event(livemode=True)

        self.assertEqual(database.get_payments()[0]["status"], "pending")

    def test_unknown_payment_reference_is_rejected(self):
        with self.assertRaises(stripe_checkout.StripeCheckoutError):
            self._send_event(reference="NEXUS-UNKNOWN")

        self.assertEqual(database.get_payments()[0]["status"], "pending")


if __name__ == "__main__":
    unittest.main()
