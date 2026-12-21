import unittest
from unittest.mock import AsyncMock, patch

from server import scheduler


class SchedulerResilienceTests(unittest.IsolatedAsyncioTestCase):
    def tearDown(self):
        scheduler._running = False
        scheduler._scheduler_task = None

    @patch(
        "server.scheduler.get_linked_users",
        side_effect=RuntimeError("database unavailable"),
    )
    @patch("server.scheduler.get_peers", return_value=[])
    @patch(
        "server.scheduler.expire_due_plans",
        return_value={"expired_users": 0, "public_keys": []},
    )
    def test_database_error_loading_linked_users_returns_controlled_result(
        self, _expire, _peers, _users
    ):
        result = scheduler.run_expiration_check()
        self.assertTrue(result["wireguard_available"])
        self.assertTrue(result["database_error"])

    async def test_unexpected_cycle_error_does_not_end_monitor_loop(self):
        scheduler._running = True
        sleep_calls = 0

        async def stop_after_second_sleep(_delay):
            nonlocal sleep_calls
            sleep_calls += 1
            if sleep_calls == 2:
                scheduler._running = False

        with patch(
            "server.scheduler.asyncio.to_thread",
            new=AsyncMock(side_effect=[RuntimeError("temporary failure"), None]),
        ) as run_cycle, patch(
            "server.scheduler.asyncio.sleep",
            new=AsyncMock(side_effect=stop_after_second_sleep),
        ):
            await scheduler.scheduler_loop()

        self.assertEqual(run_cycle.await_count, 2)
        self.assertEqual(sleep_calls, 2)


if __name__ == "__main__":
    unittest.main()
