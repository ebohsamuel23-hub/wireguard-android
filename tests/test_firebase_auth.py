import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database
from server import firebase_auth


class FirebasePhoneAccountTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-auth-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_first_verified_phone_creates_account(self):
        result = firebase_auth.get_or_create_phone_account("uid-1", "+12025550101")
        self.assertTrue(result["created"])
        self.assertEqual(result["phone_number"], "+12025550101")

    def test_same_firebase_user_reuses_account(self):
        first = firebase_auth.get_or_create_phone_account("uid-2", "+12025550102")
        second = firebase_auth.get_or_create_phone_account("uid-2", "+12025550102")
        self.assertEqual(first["account_id"], second["account_id"])
        self.assertFalse(second["created"])

    def test_changed_phone_updates_existing_firebase_account(self):
        first = firebase_auth.get_or_create_phone_account("uid-3", "+12025550103")
        second = firebase_auth.get_or_create_phone_account("uid-3", "+12025550104")
        self.assertEqual(first["account_id"], second["account_id"])
        self.assertEqual(second["phone_number"], "+12025550104")

    def test_phone_cannot_be_claimed_by_another_firebase_account(self):
        firebase_auth.get_or_create_phone_account("uid-4", "+12025550105")
        with self.assertRaises(ValueError):
            firebase_auth.get_or_create_phone_account("uid-5", "+12025550105")

    def test_firebase_token_must_contain_verified_phone_identity(self):
        with patch.object(firebase_auth, "_get_firebase_app", return_value=object()), \
             patch("firebase_admin.auth.verify_id_token", return_value={
                 "uid": "uid-6", "phone_number": "+12025550106",
                 "phone_number_verified": True
             }):
            identity = firebase_auth.verify_firebase_phone_token("x" * 120)
        self.assertEqual(identity["firebase_uid"], "uid-6")

    def test_token_without_phone_is_rejected(self):
        with patch.object(firebase_auth, "_get_firebase_app", return_value=object()), \
             patch("firebase_admin.auth.verify_id_token", return_value={"uid": "uid-7"}):
            with self.assertRaises(ValueError):
                firebase_auth.verify_firebase_phone_token("x" * 120)

    def test_session_token_round_trip(self):
        with patch.dict("os.environ", {"NEXUS_SESSION_SECRET": "s" * 40}):
            token = firebase_auth.create_session_token(12, "firebase-uid", "+12025550111")
            payload = firebase_auth.verify_session_token(token)
        self.assertEqual(payload["sub"], 12)
        self.assertEqual(payload["firebase_uid"], "firebase-uid")

    def test_session_token_tampering_is_rejected(self):
        with patch.dict("os.environ", {"NEXUS_SESSION_SECRET": "s" * 40}):
            token = firebase_auth.create_session_token(12, "firebase-uid", "+12025550111")
            tampered = token[:-1] + ("A" if token[-1] != "A" else "B")
            with self.assertRaises(ValueError):
                firebase_auth.verify_session_token(tampered)

    def test_session_token_requires_strong_secret(self):
        with patch.dict("os.environ", {"NEXUS_SESSION_SECRET": "short"}):
            with self.assertRaises(RuntimeError):
                firebase_auth.create_session_token(12, "firebase-uid", "+12025550111")


if __name__ == "__main__":
    unittest.main()
