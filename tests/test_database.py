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
        with database.get_connection() as db:
            db.execute("UPDATE users SET quota_bytes = 10 WHERE id = ?", (user["id"],))
        result = database.record_usage(user["id"], 10)
        self.assertFalse(result["active"])
        self.assertEqual(result["remaining_bytes"], 0)

    def test_expired_plan_is_deactivated(self):
        user = database.create_user("client002", "24h_50")
        past = (datetime.now(timezone.utc) - timedelta(minutes=1)).isoformat()
        with database.get_connection() as db:
            db.execute("UPDATE users SET expires_at = ? WHERE id = ?", (past, user["id"]))
        result = database.expire_due_plans()
        self.assertEqual(result["expired_users"], 1)
        self.assertFalse(database.get_user(user["id"])["active"])


    def test_wireguard_counters_enforce_quota_and_return_cutoff(self):
        user = database.create_user("client003", "24h_50")
        public_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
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
        public_key = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
        database.link_user_public_key(user["id"], public_key, 100, 200)
        result = database.record_peer_usage(public_key, 7, 9)
        self.assertEqual(result["bytes_added"], 16)

    def test_wireguard_allowed_ips_are_persisted_for_safe_reactivation(self):
        user = database.create_user("client006", "24h_50")
        public_key = "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD="
        allowed_ips = "10.66.0.6/32,fd66::6/128"
        database.link_user_public_key(
            user["id"], public_key, 0, 0, allowed_ips
        )
        linked = database.get_linked_users()
        saved = next(item for item in linked if item["id"] == user["id"])
        self.assertEqual(saved["allowed_ips"], allowed_ips)

    def test_old_database_schema_migrates_allowed_ips_column(self):
        with database.get_connection() as db:
            columns = {
                row["name"] for row in db.execute("PRAGMA table_info(users)")
            }
        self.assertIn("allowed_ips", columns)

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


if __name__ == "__main__":
    unittest.main()
