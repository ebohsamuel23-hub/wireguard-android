import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database, scheduler
from server.wireguard import WireGuardNotConfigured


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

    def test_scheduler_polls_mtn_payments_even_without_wireguard(self):
        scheduler._last_payment_poll = 0.0
        pending = [{
            "transaction_id": "NEXUS-TEST-REFERENCE",
            "country_code": "CM",
            "provider_reference": "123e4567-e89b-42d3-a456-426614174000",
        }]
        with patch.object(scheduler, "get_pending_mtn_payments", return_value=pending), patch(
            "server.payments.sync_mtn_payment_status",
            return_value={"status": "paid"},
        ) as sync, patch.object(
            scheduler, "get_peers",
            side_effect=WireGuardNotConfigured("wg absent"),
        ):
            result = scheduler.run_expiration_check()
        self.assertFalse(result["wireguard_available"])
        self.assertEqual(result["payment_checks"], 1)
        self.assertEqual(result["payment_activations"], 1)
        sync.assert_called_once_with("NEXUS-TEST-REFERENCE")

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


    def test_scheduler_disables_peer_when_plan_duration_expires(self):
        from datetime import datetime, timedelta, timezone

        public_key = "DDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDDD="
        user = self._create_linked_user(
            "expiry001", public_key, rx=0, tx=0, quota=100
        )
        expired_at = (datetime.now(timezone.utc) - timedelta(seconds=1)).isoformat()
        with database.get_connection() as db:
            db.execute(
                "UPDATE users SET expires_at = ? WHERE id = ?",
                (expired_at, user["id"]),
            )

        with patch.object(scheduler, "get_peers", return_value=[]), \
             patch.object(scheduler, "disable_peer") as disable:
            result = scheduler.run_expiration_check()

        saved = database.get_user(user["id"])
        self.assertEqual(result["expired_users"], 1)
        self.assertFalse(saved["active"])
        self.assertEqual(result["peers_disabled"], 1)
        disable.assert_called_once_with(public_key)

    def test_scheduler_retries_removal_for_an_already_inactive_peer(self):
        public_key = "EEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEEE="
        user = self._create_linked_user(
            "expiry002", public_key, rx=0, tx=0, quota=100
        )
        with database.get_connection() as db:
            db.execute(
                "UPDATE users SET active = 0 WHERE id = ?",
                (user["id"],),
            )

        with patch.object(scheduler, "get_peers", return_value=[{
            "public_key": public_key,
            "transfer_rx": 0,
            "transfer_tx": 0,
        }]), patch.object(scheduler, "disable_peer") as disable:
            result = scheduler.run_expiration_check()

        self.assertFalse(database.get_user(user["id"])["active"])
        self.assertEqual(result["peers_disabled"], 1)
        disable.assert_called_once_with(public_key)


if __name__ == "__main__":
    unittest.main()
