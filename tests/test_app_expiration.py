import unittest
from unittest.mock import patch

from server import app


class ExpirationPeerRemovalTests(unittest.TestCase):
    @patch("server.app.disable_peer")
    @patch(
        "server.app.expire_due_plans",
        return_value={
            "expired_users": 2,
            "public_keys": ["key-one", "key-two"],
        },
    )
    def test_expiration_removes_every_expired_peer(self, _expire, disable):
        result = app.expire_and_disable_peers()

        self.assertEqual(result["expired_users"], 2)
        self.assertEqual(result["peers_disabled"], 2)
        self.assertEqual(result["peer_disable_failures"], 0)
        self.assertEqual(
            [call.args[0] for call in disable.call_args_list],
            ["key-one", "key-two"],
        )

    @patch(
        "server.app.disable_peer",
        side_effect=[app.WireGuardError("offline"), True],
    )
    @patch(
        "server.app.expire_due_plans",
        return_value={
            "expired_users": 2,
            "public_keys": ["key-one", "key-two"],
        },
    )
    def test_failed_peer_removal_is_reported(self, _expire, _disable):
        result = app.expire_and_disable_peers()

        self.assertEqual(result["peers_disabled"], 1)
        self.assertEqual(result["peer_disable_failures"], 1)


if __name__ == "__main__":
    unittest.main()
