import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database
from server.client_identity import init_client_identity
from server.client_requests import (
    init_client_requests,
    create_client_request,
    link_client_request,
    authenticate_client_token,
)


class ClientNotificationAccessTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-notifications-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()
        init_client_identity()
        init_client_requests()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def _linked_client(self, username, phone):
        user = database.create_user(username, "24h_50")
        request = create_client_request(phone, f"{username}@example.com")
        linked = link_client_request(request["request_id"], user["id"])
        return user, linked["client_access_token"]

    def test_client_token_only_reads_its_own_notifications(self):
        first, first_token = self._linked_client("notify_client_a", "+237600000001")
        second, second_token = self._linked_client("notify_client_b", "+237600000002")

        with database.get_connection() as db:
            database.add_notification_event(
                db, first["id"], "purchase_received", "Achat reçu",
                "Demande de paiement reçue.", f"purchase:{first['id']}"
            )
            database.add_notification_event(
                db, second["id"], "plan_activated", "Forfait activé",
                "Ton forfait est actif.", f"activation:{second['id']}"
            )
            db.commit()

        first_user_id = authenticate_client_token(first_token)
        second_user_id = authenticate_client_token(second_token)
        self.assertEqual(first_user_id, first["id"])
        self.assertEqual(second_user_id, second["id"])

        first_events = database.get_user_notifications(first_user_id)
        second_events = database.get_user_notifications(second_user_id)
        self.assertEqual([event["event_type"] for event in first_events], ["purchase_received"])
        self.assertEqual([event["event_type"] for event in second_events], ["plan_activated"])
        self.assertNotIn("client_id", first_events[0])

    def test_client_cannot_mark_another_clients_notification_as_read(self):
        first, first_token = self._linked_client("notify_owner", "+237600000003")
        second, second_token = self._linked_client("notify_other", "+237600000004")

        with database.get_connection() as db:
            database.add_notification_event(
                db, first["id"], "purchase_received", "Achat reçu",
                "Demande reçue.", f"purchase:{first['id']}"
            )
            db.commit()
            notification_id = db.execute(
                "SELECT id FROM notification_events WHERE user_id = ?",
                (first["id"],)
            ).fetchone()["id"]

        authenticated_other = authenticate_client_token(second_token)
        self.assertEqual(authenticated_other, second["id"])
        self.assertFalse(database.mark_notification_read(authenticated_other, notification_id))

        authenticated_owner = authenticate_client_token(first_token)
        self.assertTrue(database.mark_notification_read(authenticated_owner, notification_id))


if __name__ == "__main__":
    unittest.main()
