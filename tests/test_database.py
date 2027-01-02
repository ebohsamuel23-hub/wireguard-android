import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest.mock import patch

from server import database


class DatabaseQuotaTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_usage_reaching_quota_deactivates_user(self):
        user = database.create_user("client001", "24h_50")
        database.link_user_public_key(user["id"], "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=", 0, 0)
        with database.get_connection() as db:
            db.execute("UPDATE users SET quota_bytes = 10 WHERE id = ?", (user["id"],))
        result = database.record_usage(user["id"], 10)
        self.assertFalse(result["active"])
        self.assertEqual(result["remaining_bytes"], 0)

    def test_expired_plan_is_deactivated(self):
        user = database.create_user("client002", "24h_50")
        database.link_user_public_key(user["id"], "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB=", 0, 0)
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        with database.get_connection() as db:
            db.execute("UPDATE users SET expires_at = ? WHERE id = ?", (past, user["id"]))
        result = database.expire_due_plans()
        self.assertEqual(result["expired_users"], 1)
        self.assertFalse(database.get_user(user["id"])["active"])


    def test_wireguard_counters_enforce_quota_and_return_cutoff(self):
        user = database.create_user("client003", "24h_50")
        public_key = "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE="
        database.link_user_public_key(user["id"], public_key, 0, 0)
        with database.get_connection() as db:
            db.execute("UPDATE users SET quota_bytes = 10 WHERE id = ?", (user["id"],))

        first = database.record_peer_usage(public_key, 6, 0)
        self.assertTrue(first["active"])
        self.assertEqual(first["used_bytes"], 6)

        second = database.record_peer_usage(public_key, 8, 3)
        self.assertFalse(second["active"])
        self.assertTrue(second["should_disable"])
        self.assertEqual(second["used_bytes"], 10)
        self.assertEqual(second["bytes_added"], 5)

    def test_wireguard_counter_reset_counts_new_counter(self):
        user = database.create_user("client004", "24h_50")
        public_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        database.link_user_public_key(user["id"], public_key, 100, 200)
        result = database.record_peer_usage(public_key, 7, 9)
        self.assertEqual(result["bytes_added"], 16)

    def test_expiration_returns_wireguard_keys_for_removal(self):
        user = database.create_user("client005", "24h_50")
        public_key = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC="
        database.link_user_public_key(user["id"], public_key, 0, 0)
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        with database.get_connection() as db:
            db.execute("UPDATE users SET expires_at = ? WHERE id = ?", (past, user["id"]))
        result = database.expire_due_plans()
        self.assertIn(public_key, result["public_keys"])
        self.assertFalse(database.get_user(user["id"])["active"])


    def test_new_account_stays_pending_until_wireguard_key_is_linked(self):
        user = database.create_user("pending01", "24h_50")
        self.assertFalse(user["active"])
        self.assertIsNone(user.get("public_key"))
        linked = database.link_user_public_key(
            user["id"], "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF=", 0, 0
        )
        self.assertTrue(linked["active"])
        self.assertEqual(linked["public_key"], "FFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFFF=")

    def test_account_cannot_be_relinked_to_a_different_key(self):
        user = database.create_user("pending02", "24h_50")
        database.link_user_public_key(
            user["id"], "GGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGGG=", 0, 0
        )
        with self.assertRaises(ValueError):
            database.link_user_public_key(
                user["id"], "HHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHHH=", 0, 0
            )


    def test_expired_plan_cannot_be_reactivated(self):
        user = database.create_user("expiry_guard1", "24h_50")
        public_key = "JJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJJ="
        database.link_user_public_key(user["id"], public_key, 0, 0)
        past = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with database.get_connection() as db:
            db.execute(
                "UPDATE users SET expires_at = ?, active = 0 WHERE id = ?",
                (past, user["id"]),
            )

        self.assertFalse(database.update_user_status(user["id"], True))
        with self.assertRaisesRegex(ValueError, "expiré"):
            database.link_user_public_key(user["id"], public_key, 0, 0)
        self.assertFalse(database.get_user(user["id"])["active"])

    def test_exhausted_quota_cannot_be_reactivated(self):
        user = database.create_user("expiry_guard2", "24h_50")
        public_key = "KKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKKK="
        database.link_user_public_key(user["id"], public_key, 0, 0)
        with database.get_connection() as db:
            db.execute(
                "UPDATE users SET quota_bytes = 1, used_bytes = 1, active = 0 WHERE id = ?",
                (user["id"],),
            )

        self.assertFalse(database.update_user_status(user["id"], True))
        with self.assertRaisesRegex(ValueError, "quota"):
            database.link_user_public_key(user["id"], public_key, 0, 0)
        self.assertFalse(database.get_user(user["id"])["active"])


    def test_quota_exhaustion_creates_one_notification(self):
        user = database.create_user("notifyquota1", "24h_50")
        database.link_user_public_key(
            user["id"], "LLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLLL=", 0, 0
        )
        with database.get_connection() as db:
            db.execute("UPDATE users SET quota_bytes = 5 WHERE id = ?", (user["id"],))
        database.record_usage(user["id"], 5)
        database.record_usage(user["id"], 1)
        events = database.get_user_notifications(user["id"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "quota_exhausted")

    def test_expiry_creates_notification_once(self):
        user = database.create_user("notifyexpiry1", "24h_50")
        database.link_user_public_key(
            user["id"], "MMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMMM=", 0, 0
        )
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        with database.get_connection() as db:
            db.execute("UPDATE users SET expires_at = ? WHERE id = ?", (past, user["id"]))
        database.expire_due_plans()
        database.expire_due_plans()
        events = database.get_user_notifications(user["id"])
        self.assertEqual(len(events), 1)
        self.assertEqual(events[0]["event_type"], "plan_expired")

if __name__ == "__main__":
    unittest.main()
