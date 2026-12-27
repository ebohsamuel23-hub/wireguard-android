import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database, beneficiary


class BeneficiaryCodeTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-beneficiary-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()
        beneficiary.init_beneficiary_schema()
        user = database.create_user("beneficiary01", "24h_50")
        payment = database.record_payment(
            user_id=user["id"], amount=50, provider="mtn_momo",
            transaction_id="NEXUS-TEST-001", payment_status="paid",
            phone_number="+237600000001", plan_code="24h_50",
            country_code="CM", currency="XAF",
        )
        self.payment_id = payment["payment_id"]

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_code_is_five_digits_and_only_hash_is_persisted(self):
        issued = beneficiary.create_activation_code(
            self.payment_id, "+237600000002"
        )
        self.assertEqual(len(issued["code"]), 5)
        self.assertTrue(issued["code"].isdigit())
        with database.get_connection() as db:
            row = db.execute(
                "SELECT * FROM beneficiary_codes WHERE payment_id = ?",
                (self.payment_id,),
            ).fetchone()
        self.assertNotIn(issued["code"], row["code_hash"])
        self.assertEqual(row["beneficiary_phone"], "+237600000002")

    def test_code_is_bound_to_beneficiary_phone_and_single_use(self):
        issued = beneficiary.create_activation_code(
            self.payment_id, "+237600000002"
        )
        with self.assertRaises(beneficiary.BeneficiaryCodeError):
            beneficiary.verify_activation_code(
                self.payment_id, "+237600000003", issued["code"]
            )
        result = beneficiary.verify_activation_code(
            self.payment_id, "+237600000002", issued["code"]
        )
        self.assertTrue(result["verified"])
        with self.assertRaises(beneficiary.BeneficiaryCodeError):
            beneficiary.verify_activation_code(
                self.payment_id, "+237600000002", issued["code"]
            )

    def test_unpaid_payment_cannot_receive_activation_code(self):
        with database.get_connection() as db:
            db.execute(
                "UPDATE payments SET status = 'pending' WHERE id = ?",
                (self.payment_id,),
            )
            db.commit()
        with self.assertRaises(beneficiary.BeneficiaryCodeError):
            beneficiary.create_activation_code(
                self.payment_id, "+237600000002"
            )

    def test_only_five_attempts_are_allowed(self):
        issued = beneficiary.create_activation_code(
            self.payment_id, "+237600000002"
        )
        for _ in range(beneficiary.MAX_ATTEMPTS):
            with self.assertRaises(beneficiary.BeneficiaryCodeError):
                beneficiary.verify_activation_code(
                    self.payment_id, "+237600000002", "99999"
                )
        with self.assertRaises(beneficiary.BeneficiaryCodeError):
            beneficiary.verify_activation_code(
                self.payment_id, "+237600000002", issued["code"]
            )


if __name__ == "__main__":
    unittest.main()
