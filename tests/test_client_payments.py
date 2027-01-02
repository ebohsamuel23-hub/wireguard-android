import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi import HTTPException

from server import app as app_module
from server import database
from server.client_identity import init_client_identity
from server.client_requests import init_client_requests, create_client_request, link_client_request


class ClientPaymentApiTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "client-payments.db"
        self.db_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.db_patch.start()
        database.init_db()
        init_client_identity()
        init_client_requests()
        self.user = database.create_user("payment_client", "24h_50")
        request = create_client_request("+237 600 000 111", "payer@example.com")
        linked = link_client_request(request["request_id"], self.user["id"])
        self.token = linked["client_access_token"]
        self.env_patch = patch.dict(os.environ, {"NEXUS_CLIENT_PAYMENTS_ENABLED": "true"})
        self.env_patch.start()
        self.data = app_module.ClientPaymentCreate(
            provider="mtn_momo",
            payer_phone_number="+237 600 000 222",
            recipient_phone_number="+237600000111",
            plan_code="24h_50",
            country_code="CM",
        )

    def tearDown(self):
        self.env_patch.stop()
        self.db_patch.stop()
        self.temp_dir.cleanup()

    def test_checkout_uses_authenticated_user_and_server_quote(self):
        expected = {"reference": "NEXUS-TEST", "status": "pending"}
        with patch.object(app_module, "create_payment_request", return_value=expected) as create:
            result = app_module.client_create_payment(self.data, self.user["id"])

        self.assertEqual(result, expected)
        create.assert_called_once_with(
            user_id=self.user["id"],
            amount=50,
            provider="mtn_momo",
            phone_number="+237600000222",
            plan_code="24h_50",
            country_code="CM",
        )

    def test_checkout_rejects_a_different_recipient_number(self):
        wrong_recipient = self.data.model_copy(update={
            "recipient_phone_number": "+237600009999"
        })
        with self.assertRaises(HTTPException) as raised:
            app_module.client_create_payment(wrong_recipient, self.user["id"])
        self.assertEqual(raised.exception.status_code, 403)

    def test_checkout_is_disabled_by_default(self):
        with patch.dict(os.environ, {"NEXUS_CLIENT_PAYMENTS_ENABLED": "false"}):
            with self.assertRaises(HTTPException) as raised:
                app_module.client_create_payment(self.data, self.user["id"])
        self.assertEqual(raised.exception.status_code, 503)

    def test_client_cannot_read_another_users_payment(self):
        other = database.create_user("payment_other", "24h_50")
        payment = database.record_payment(
            user_id=other["id"],
            amount=50,
            provider="mtn_momo",
            transaction_id="NEXUS-OTHER-PAYMENT",
            payment_status="pending",
            phone_number="+237600000333",
            plan_code="24h_50",
            country_code="CM",
            currency="XAF",
        )
        with self.assertRaises(HTTPException) as raised:
            app_module.client_payment_status("NEXUS-OTHER-PAYMENT", self.user["id"])
        self.assertEqual(raised.exception.status_code, 404)


if __name__ == "__main__":
    unittest.main()
