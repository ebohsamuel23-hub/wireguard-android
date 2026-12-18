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


if __name__ == "__main__":
    unittest.main()
