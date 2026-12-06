import json
import logging
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from api_clients import DexcomClient, SkylightClient
from healthcheck import check_health
from observability import HealthMonitor, ServiceStatus, configure_logging, LOGGER


class TestHealthMonitor(unittest.TestCase):
    def setUp(self):
        directory = TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.path = Path(directory.name) / "health.json"
        self.monitor = HealthMonitor(self.path)

    def publish(self, state="running", dexcom=None, skylight=None):
        with patch("observability.time.time", return_value=1000):
            self.assertTrue(self.monitor.publish(state, dexcom, skylight))

    def test_missing_file(self):
        self.assertFalse(check_health(self.path, now=1000)[0])

    def test_running_and_fresh(self):
        self.publish()
        self.assertTrue(check_health(self.path, now=1050)[0])

    def test_degraded_services_still_live(self):
        service = ServiceStatus()
        service.failure(OSError("sensitive text"))
        self.publish(dexcom=service, skylight=service)
        self.assertTrue(check_health(self.path, now=1050)[0])
        data = json.loads(self.path.read_text())
        self.assertEqual(data["services"]["dexcom"]["status"], "error")
        self.assertNotIn("sensitive text", self.path.read_text())

    def test_stale_heartbeat(self):
        self.publish()
        self.assertFalse(check_health(self.path, 300, now=1301)[0])

    def test_future_heartbeat(self):
        self.publish()
        self.assertFalse(check_health(self.path, now=990)[0])

    def test_non_running_states(self):
        for state in ("starting", "stopping", "stopped"):
            with self.subTest(state=state):
                self.publish(state)
                self.assertFalse(check_health(self.path, now=1000)[0])

    def test_malformed_health_file(self):
        for value in ("{", "[]", '{"heartbeat_epoch":true,"state":"running"}',
                      '{"heartbeat_epoch":NaN,"state":"running"}'):
            with self.subTest(value=value):
                self.path.write_text(value, encoding="utf-8")
                self.assertFalse(check_health(self.path, now=1000)[0])

    def test_replacement_leaves_no_temp_files(self):
        self.publish("starting")
        self.publish("running")
        self.assertEqual(list(self.path.parent.iterdir()), [self.path])
        self.assertEqual(json.loads(self.path.read_text())["state"], "running")

    def test_write_failure_does_not_crash(self):
        monitor = HealthMonitor(self.path.parent / "missing" / "health.json")
        with self.assertLogs(LOGGER, "WARNING"):
            self.assertFalse(monitor.publish("running"))

    def test_service_status_recovery(self):
        service = ServiceStatus()
        service.failure(RuntimeError("private message"))
        self.assertEqual(service.last_error, "RuntimeError")
        self.assertIsNotNone(service.last_failure_at)
        service.success()
        self.assertEqual(service.status, "ok")
        self.assertIsNone(service.last_error)
        self.assertIsNotNone(service.last_success_at)

    def test_log_levels(self):
        old_handlers, old_level, old_propagate = LOGGER.handlers[:], LOGGER.level, LOGGER.propagate
        try:
            configure_logging("WARNING")
            self.assertFalse(LOGGER.isEnabledFor(logging.INFO))
            self.assertTrue(LOGGER.isEnabledFor(logging.WARNING))
            self.assertFalse(LOGGER.propagate)
        finally:
            LOGGER.handlers[:] = old_handlers
            LOGGER.setLevel(old_level)
            LOGGER.propagate = old_propagate


CREDS = SimpleNamespace(dexcom_username="test", dexcom_password="test",
                       skylight_email="test@example.com", skylight_password="test")


class TestClientTelemetry(unittest.IsolatedAsyncioTestCase):
    @patch("api_clients.Dexcom")
    async def test_dexcom_telemetry(self, factory):
        factory.return_value.get_current_glucose_reading.side_effect = [None, OSError("private")]
        client = DexcomClient(CREDS, "us")
        self.assertIsNone(client.get_current_glucose_reading())
        self.assertEqual(client.health.status, "ok")
        self.assertIsNotNone(client.health.last_success_at)
        with self.assertRaises(OSError):
            client.get_current_glucose_reading()
        self.assertEqual(client.health.status, "error")
        self.assertEqual(client.health.last_error, "OSError")

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_skylight_telemetry(self, factory, auth):
        factory.return_value = AsyncMock()
        factory.return_value.get_calendar_events.side_effect = [[], OSError("private")]
        async with SkylightClient(CREDS) as client:
            await client.get_calendar_events("test-frame")
            self.assertEqual(client.health.status, "ok")
            self.assertIsNotNone(client.health.last_success_at)
            with self.assertRaises(OSError):
                await client.get_calendar_events("test-frame")
            self.assertEqual(client.health.status, "error")
            self.assertEqual(client.health.last_error, "OSError")


if __name__ == "__main__":
    unittest.main(verbosity=2)
