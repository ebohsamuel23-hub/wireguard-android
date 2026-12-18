import unittest
from datetime import datetime, timedelta, timezone

from server.quota import Achat, Client, Plan


class QuotaClientTests(unittest.TestCase):
    def setUp(self):
        self.now = datetime(2026, 12, 18, 12, 0, tzinfo=timezone.utc)
        self.plan = Plan("test", 1, 100, timedelta(hours=24))

    def test_first_counter_read_is_baseline(self):
        client = Client()
        client.ajouter(self.plan)
        self.assertTrue(client.tick(500, self.now))
        self.assertEqual(client.achats[0].utilise, 0)

    def test_quota_exhaustion_stops_access(self):
        client = Client()
        client.ajouter(self.plan)
        self.assertTrue(client.tick(0, self.now))
        self.assertFalse(client.tick(100, self.now + timedelta(seconds=1)))
        self.assertEqual(client.achats[0].utilise, 100)

    def test_duration_expiration_stops_access(self):
        client = Client()
        client.ajouter(self.plan)
        self.assertTrue(client.tick(0, self.now))
        self.assertFalse(client.tick(0, self.now + timedelta(hours=25)))

    def test_second_plan_waits_until_first_is_consumed(self):
        second = Plan("second", 1, 50, timedelta(hours=24))
        client = Client()
        client.ajouter(self.plan)
        client.ajouter(second)
        self.assertTrue(client.tick(0, self.now))
        self.assertTrue(client.tick(100, self.now + timedelta(seconds=1)))
        self.assertEqual(client.achats[1].utilise, 0)
        self.assertTrue(client.tick(125, self.now + timedelta(seconds=2)))
        self.assertEqual(client.achats[1].utilise, 25)


if __name__ == "__main__":
    unittest.main()
