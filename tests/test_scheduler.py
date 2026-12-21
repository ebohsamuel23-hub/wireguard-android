import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database, scheduler


class SchedulerUsageTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def _create_linked_user(self, username, public_key, rx=0, tx=0, quota=100):
        user = database.create_user(username, "24h_50")
        database.link_user_public_key(user["id"], public_key, rx, tx)
        with database.get_connection() as db:
            db.execute(
                "UPDATE users SET quota_bytes = ? WHERE id = ?",
                (quota, user["id"]),
            )
        return user

    def test_scheduler_records_rx_and_tx_deltas_from_wireguard(self):
        public_key = "AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="
        user = self._create_linked_user(
            "usage001", public_key, rx=100, tx=200, quota=100
        )

        with patch.object(scheduler, "get_peers", return_value=[{
            "public_key": public_key,
            "transfer_rx": 130,
            "transfer_tx": 250,
        }]), patch.object(scheduler, "disable_peer") as disable:
            result = scheduler.run_expiration_check()

        saved = database.get_user(user["id"])
        self.assertTrue(result["wireguard_available"])
        self.assertEqual(result["usage_updates"], 1)
        self.assertEqual(saved["used_bytes"], 80)
        self.assertEqual(saved["last_rx_bytes"], 130)
        self.assertEqual(saved["last_tx_bytes"], 250)
        disable.assert_not_called()

    def test_scheduler_disables_peer_when_combined_rx_tx_reaches_quota(self):
        public_key = "BBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBBB="
        user = self._create_linked_user(
            "usage002", public_key, rx=10, tx=20, quota=50
        )

        with patch.object(scheduler, "get_peers", return_value=[{
            "public_key": public_key,
            "transfer_rx": 35,
            "transfer_tx": 45,
        }]), patch.object(scheduler, "disable_peer") as disable:
            result = scheduler.run_expiration_check()

        saved = database.get_user(user["id"])
        self.assertEqual(saved["used_bytes"], 50)
        self.assertFalse(saved["active"])
        self.assertEqual(result["usage_updates"], 1)
        self.assertEqual(result["peers_disabled"], 1)
        disable.assert_called_once_with(public_key)

    def test_scheduler_handles_wireguard_counter_reset_without_negative_usage(self):
        public_key = "CCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCCC="
        user = self._create_linked_user(
            "usage003", public_key, rx=100, tx=200, quota=100
        )

        with patch.object(scheduler, "get_peers", return_value=[{
            "public_key": public_key,
            "transfer_rx": 7,
            "transfer_tx": 9,
        }]), patch.object(scheduler, "disable_peer") as disable:
            scheduler.run_expiration_check()

        saved = database.get_user(user["id"])
        self.assertEqual(saved["used_bytes"], 16)
        self.assertEqual(saved["last_rx_bytes"], 7)
        self.assertEqual(saved["last_tx_bytes"], 9)
        disable.assert_not_called()


if __name__ == "__main__":
    unittest.main()
