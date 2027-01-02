import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from server import database
from server.client_identity import init_client_identity


class ClientIdentityTests(unittest.TestCase):
    def setUp(self):
        self.temp_dir = tempfile.TemporaryDirectory()
        self.db_path = Path(self.temp_dir.name) / "nexus-identity-test.db"
        self.path_patch = patch.object(database, "DATABASE_PATH", self.db_path)
        self.path_patch.start()
        database.init_db()

    def tearDown(self):
        self.path_patch.stop()
        self.temp_dir.cleanup()

    def test_existing_and_new_accounts_receive_permanent_unique_ids(self):
        old_user = database.create_user("identity_old", "24h_50")
        init_client_identity()

        first_id = database.get_user(old_user["id"])["client_id"]
        self.assertRegex(first_id, r"^[A-Z0-9]{16}$")

        # Re-running startup migration must not rotate an existing identifier.
        init_client_identity()
        self.assertEqual(database.get_user(old_user["id"])["client_id"], first_id)

        new_user = database.create_user("identity_new", "24h_50")
        second_id = database.get_user(new_user["id"])["client_id"]
        self.assertRegex(second_id, r"^[A-Z0-9]{16}$")
        self.assertNotEqual(first_id, second_id)


if __name__ == "__main__":
    unittest.main()
