import subprocess
import unittest
from unittest.mock import Mock, patch

from server import wireguard


class WireGuardCommandTests(unittest.TestCase):
    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_check_interface_uses_configured_interface(self, run, _which):
        run.return_value = Mock(returncode=0, stdout="interface: wg0", stderr="")
        result = wireguard.check_interface()
        self.assertEqual(result["interface"], wireguard.WG_INTERFACE)
        self.assertTrue(result["available"])
        run.assert_called_once_with(
            ["wg", "show", wireguard.WG_INTERFACE],
            capture_output=True, text=True, timeout=10, check=False
        )

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_get_peers_parses_dump_counters(self, run, _which):
        run.return_value = Mock(
            returncode=0,
            stdout=(
                "private\tpublic\tlisten\tfwmark\n"
                "PUBKEY\tpsk\tendpoint\t10.0.0.2/32\t123\t456\t789\t25\n"
            ),
            stderr="",
        )
        peers = wireguard.get_peers()
        self.assertEqual(len(peers), 1)
        self.assertEqual(peers[0]["public_key"], "PUBKEY")
        self.assertEqual(peers[0]["allowed_ips"], "10.0.0.2/32")
        self.assertEqual(peers[0]["transfer_rx"], 456)
        self.assertEqual(peers[0]["transfer_tx"], 789)

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_disable_peer_removes_only_requested_peer(self, run, _which):
        run.return_value = Mock(returncode=0, stdout="", stderr="")
        self.assertTrue(wireguard.disable_peer("PUBLIC_KEY"))
        args = run.call_args.args[0]
        self.assertEqual(args, [
            "wg", "set", wireguard.WG_INTERFACE, "peer",
            "PUBLIC_KEY", "remove"
        ])

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_enable_peer_sets_allowed_ips(self, run, _which):
        run.return_value = Mock(returncode=0, stdout="", stderr="")
        self.assertTrue(wireguard.enable_peer("PUBLIC_KEY", "10.0.0.2/32"))
        self.assertEqual(run.call_args.args[0], [
            "wg", "set", wireguard.WG_INTERFACE, "peer",
            "PUBLIC_KEY", "allowed-ips", "10.0.0.2/32"
        ])

    @patch("server.wireguard.shutil.which", return_value=None)
    def test_missing_wireguard_binary_is_reported(self, _which):
        with self.assertRaises(wireguard.WireGuardNotConfigured):
            wireguard.check_interface()

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_nonzero_wireguard_exit_is_reported(self, run, _which):
        run.return_value = Mock(returncode=1, stdout="", stderr="permission denied")
        with self.assertRaisesRegex(wireguard.WireGuardError, "permission denied"):
            wireguard.check_interface()

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run", side_effect=subprocess.TimeoutExpired("wg", 10))
    def test_wireguard_timeout_is_reported(self, _run, _which):
        with self.assertRaises(wireguard.WireGuardError):
            wireguard.check_interface()

    @patch("server.wireguard.shutil.which", return_value="/usr/bin/wg")
    @patch("server.wireguard.subprocess.run")
    def test_empty_peer_key_is_rejected_before_command(self, run, _which):
        with self.assertRaises(ValueError):
            wireguard.disable_peer("")
        run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
