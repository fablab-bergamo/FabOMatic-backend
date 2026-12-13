"""Test the main loop of the backend: it must survive whatever happens in a round (audit M8)."""

# pylint: disable=missing-function-docstring,missing-class-docstring

import socket
import unittest
from unittest.mock import patch

from tests.common import get_empty_test_db  # must come first: switches FabConfig to the test settings
from FabOMatic.__main__ import Backend, mainLoopRound
from FabOMatic.mqtt.MQTTInterface import MQTTInterface


class FakeBackend:
    """A backend whose steps can fail."""

    def __init__(self, connected=True, fail=()):
        self.connected = connected
        self.fail = set(fail)
        self.calls = []

    def _step(self, name, result=None):
        self.calls.append(name)
        if name in self.fail:
            raise RuntimeError(f"{name} failed")
        return result

    def connect(self):
        return self._step("connect", True)

    def publishStats(self):
        self._step("publishStats")

    def closeOrphans(self):
        self._step("closeOrphans")


class TestMainLoop(unittest.TestCase):
    def test_connected_round_publishes_and_closes_orphans(self):
        back = FakeBackend()
        mainLoopRound(back)
        self.assertEqual(back.calls, ["publishStats", "closeOrphans"])

    def test_disconnected_round_reconnects(self):
        back = FakeBackend(connected=False)
        mainLoopRound(back)
        self.assertEqual(back.calls, ["connect"])

    def test_no_step_can_end_the_loop(self):
        for connected, step in [(True, "publishStats"), (True, "closeOrphans"), (False, "connect")]:
            back = FakeBackend(connected=connected, fail=[step])
            with self.assertLogs(level="ERROR") as logs:
                mainLoopRound(back)  # must not raise
            self.assertIn(f"{step} failed", "\n".join(logs.output))
            # The next round works again
            back.fail.clear()
            back.calls.clear()
            mainLoopRound(back)
            self.assertIn(step, back.calls)

    def test_exit_requests_are_not_swallowed(self):
        # Ctrl+C and sys.exit must still stop the backend
        for request in [KeyboardInterrupt, SystemExit]:
            back = FakeBackend()
            back.publishStats = lambda request=request: (_ for _ in ()).throw(request())
            with self.assertRaises(request):
                mainLoopRound(back)


class TestStatsWithoutResolvableHostName(unittest.TestCase):
    def test_stats_do_not_need_the_address_of_the_host(self):
        mqtt = MQTTInterface()
        with patch.object(socket, "gethostbyname", side_effect=socket.gaierror("Name or service not known")):
            stats = mqtt.stats()
        self.assertEqual(stats["Backend IP"], "")
        self.assertEqual(stats["Backend host"], socket.gethostname())
        self.assertEqual(set(stats), {"Connected", "Backend host", "Backend IP", "Received", "Sent"})

    def test_publish_stats_while_disconnected_does_not_raise(self):
        mqtt = MQTTInterface()
        with patch.object(socket, "gethostbyname", side_effect=socket.gaierror("Name or service not known")):
            with self.assertLogs(level="ERROR"):
                mqtt.publishStats()


class TestBackendConnect(unittest.TestCase):
    """Backend.connect runs again at every lost connection to the broker."""

    def setUp(self):
        get_empty_test_db()
        self.backend = Backend()
        self.migrations = 0
        self.broker_up = False
        real_update = self.backend._db.createAndUpdateDatabase

        def update():
            self.migrations += 1
            real_update()

        def connect():
            if not self.broker_up:
                raise ConnectionRefusedError("broker down")

        self.backend._db.createAndUpdateDatabase = update
        self.backend._mqtt.connect = connect

    def test_database_is_migrated_once_while_the_broker_is_down(self):
        for _ in range(3):
            self.assertFalse(self.backend.connect())
        self.broker_up = True
        self.assertTrue(self.backend.connect())
        self.assertTrue(self.backend.connect())
        self.assertEqual(self.migrations, 1)

    def test_failed_migration_is_tried_again(self):
        def broken():
            self.migrations += 1
            raise RuntimeError("database locked")

        working = self.backend._db.createAndUpdateDatabase
        self.backend._db.createAndUpdateDatabase = broken
        self.broker_up = True
        self.assertFalse(self.backend.connect())
        self.backend._db.createAndUpdateDatabase = working
        self.assertTrue(self.backend.connect())
        self.assertEqual(self.migrations, 2)


if __name__ == "__main__":
    unittest.main()
