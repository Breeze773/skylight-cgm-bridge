import asyncio
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch

from pydexcom.errors import AccountError, SessionError
from pyskylight import AuthenticationError
from api_clients import (DexcomClient, SkylightClient, ReconnectCooldownError,
                         RetryPolicy, Backoff, rate_limit_delay)

CREDS = SimpleNamespace(
    dexcom_username="test-user", dexcom_password="test-password",
    skylight_email="test@example.com", skylight_password="test-password",
)


class TestDexcomClient(unittest.TestCase):
    @patch("api_clients.Dexcom")
    def test_lazy_initialization_and_reuse(self, factory):
        client = DexcomClient(CREDS, "us")
        factory.assert_not_called()
        client.get_current_glucose_reading()
        client.get_current_glucose_reading()
        factory.assert_called_once()
        self.assertEqual(factory.return_value.get_current_glucose_reading.call_count, 2)

    @patch("api_clients.Dexcom")
    def test_session_recovery(self, factory):
        first, second = Mock(), Mock()
        first.get_current_glucose_reading.side_effect = SessionError()
        second.get_current_glucose_reading.return_value = "reading"
        factory.side_effect = [first, second]
        client = DexcomClient(CREDS, "us")
        with patch("api_clients.monotonic", return_value=100):
            with self.assertRaises(SessionError):
                client.get_current_glucose_reading()
            with self.assertRaises(ReconnectCooldownError):
                client.get_current_glucose_reading()
            factory.assert_called_once()
        with patch("api_clients.monotonic", return_value=400):
            self.assertEqual(client.get_current_glucose_reading(), "reading")
        self.assertEqual(factory.call_count, 2)

    @patch("api_clients.Dexcom")
    def test_startup_authentication_failure(self, factory):
        factory.side_effect = AccountError()
        client = DexcomClient(CREDS, "us")
        with self.assertRaises(AccountError):
            client.get_current_glucose_reading()
        with self.assertRaises(ReconnectCooldownError):
            client.get_current_glucose_reading()
        factory.assert_called_once()

    @patch("api_clients.Dexcom")
    def test_network_error_does_not_force_login(self, factory):
        factory.return_value.get_current_glucose_reading.side_effect = [
            OSError("simulated network failure"), None
        ]
        client = DexcomClient(CREDS, "us")
        with patch("api_clients.monotonic", return_value=100):
            with self.assertRaises(OSError):
                client.get_current_glucose_reading()
            with self.assertRaises(ReconnectCooldownError):
                client.get_current_glucose_reading()
        with patch("api_clients.monotonic", return_value=160):
            self.assertIsNone(client.get_current_glucose_reading())
        factory.assert_called_once()


class TestSkylightClient(unittest.IsolatedAsyncioTestCase):
    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_lazy_initialization_reuse_and_close(self, factory, auth):
        factory.return_value = AsyncMock()
        async with SkylightClient(CREDS) as client:
            factory.assert_not_called()
            await client.get_calendar_events("frame")
            await client.get_calendar_events("frame")
            factory.assert_called_once()
        factory.return_value.close.assert_awaited_once()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_authentication_recovery(self, factory, auth):
        first, second = AsyncMock(), AsyncMock()
        first.get_calendar_events.side_effect = AuthenticationError("test")
        second.get_calendar_events.return_value = []
        factory.side_effect = [first, second]
        async with SkylightClient(CREDS) as client:
            with patch("api_clients.monotonic", return_value=100):
                with self.assertRaises(AuthenticationError):
                    await client.get_calendar_events("frame")
                first.close.assert_awaited_once()
                with self.assertRaises(ReconnectCooldownError):
                    await client.get_calendar_events("frame")
                factory.assert_called_once()
            with patch("api_clients.monotonic", return_value=400):
                self.assertEqual(await client.get_calendar_events("frame"), [])
            self.assertEqual(factory.call_count, 2)
        second.close.assert_awaited_once()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_failed_creation_not_replayed(self, factory, auth):
        factory.return_value = AsyncMock()
        factory.return_value.create_calendar_event.side_effect = TimeoutError()
        async with SkylightClient(CREDS) as client:
            with self.assertRaises(TimeoutError):
                await client.create_calendar_event("frame", summary="TEST")
            factory.return_value.create_calendar_event.assert_awaited_once()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_failed_deletion_not_replayed(self, factory, auth):
        factory.return_value = AsyncMock()
        factory.return_value.delete_calendar_event.side_effect = TimeoutError()
        async with SkylightClient(CREDS) as client:
            with self.assertRaises(TimeoutError):
                await client.delete_calendar_event("frame", "event")
            factory.return_value.delete_calendar_event.assert_awaited_once()


class TestBackoff(unittest.TestCase):
    def test_exponential_cap(self):
        backoff = Backoff(RetryPolicy())
        with patch("api_clients.monotonic", return_value=100):
            for delay in [60, 120, 240, 480, 900, 900]:
                backoff.fail()
                self.assertEqual(backoff.retry_at, 100 + delay)

    def test_reset_after_success(self):
        backoff = Backoff(RetryPolicy())
        with patch("api_clients.monotonic", return_value=100):
            backoff.fail()
            backoff.fail()
            backoff.reset()
            backoff.check("test")
            backoff.fail()
            self.assertEqual(backoff.retry_at, 160)

    def test_custom_policy(self):
        policy = RetryPolicy.from_config({"initial_seconds": 10, "maximum_seconds": 20})
        backoff = Backoff(policy)
        with patch("api_clients.monotonic", return_value=100):
            backoff.fail()
            self.assertEqual(backoff.retry_at, 110)
            backoff.fail()
            self.assertEqual(backoff.retry_at, 120)

    def test_invalid_policy(self):
        for config in [[], {"initial_seconds": 0}, {"auth_seconds": 1},
                       {"maximum_seconds": 10}, {"unknown": 2},
                       {"skylight_timeout_seconds": True}]:
            with self.subTest(config=config), self.assertRaises(ValueError):
                RetryPolicy.from_config(config)

    def test_rate_limit_retry_after(self):
        error = RuntimeError("test")
        error.response = SimpleNamespace(status_code=429, headers={"Retry-After": "1200"})
        wrapped = RuntimeError("wrapped")
        wrapped.__cause__ = error
        self.assertEqual(rate_limit_delay(wrapped, RetryPolicy()), 1200)

    def test_rate_limit_minimum(self):
        error = type("RateLimitError", (RuntimeError,), {})()
        self.assertEqual(rate_limit_delay(error, RetryPolicy()), 300)


class TestRetryIntegration(unittest.IsolatedAsyncioTestCase):
    @patch("api_clients.Dexcom")
    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_independent_service_cooldowns(self, skylight_factory, auth, dexcom_factory):
        dexcom_factory.return_value.get_current_glucose_reading.side_effect = OSError()
        skylight_factory.return_value = AsyncMock()
        dexcom = DexcomClient(CREDS, "us")
        async with SkylightClient(CREDS) as skylight:
            with patch("api_clients.monotonic", return_value=100):
                with self.assertRaises(OSError):
                    dexcom.get_current_glucose_reading()
                with self.assertRaises(ReconnectCooldownError):
                    dexcom.get_current_glucose_reading()
                await skylight.get_calendar_events("frame")
                skylight_factory.return_value.get_calendar_events.assert_awaited_once()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_skylight_operation_timeout(self, factory, auth):
        factory.return_value = AsyncMock()

        async def slow(*args, **kwargs):
            await asyncio.sleep(10)

        factory.return_value.create_calendar_event.side_effect = slow
        policy = RetryPolicy(skylight_timeout_seconds=0.01)
        async with SkylightClient(CREDS, policy) as client:
            with self.assertRaises(TimeoutError):
                await client.create_calendar_event("frame", summary="TEST")
            with self.assertRaises(ReconnectCooldownError):
                await client.create_calendar_event("frame", summary="TEST")
            factory.return_value.create_calendar_event.assert_awaited_once()
            factory.return_value.close.assert_awaited_once()


class TestSkylightColorUpdates(unittest.IsolatedAsyncioTestCase):

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_summary_only_update(self, factory, auth):
        factory.return_value = AsyncMock()

        async with SkylightClient(CREDS) as client:
            await client.update_calendar_event(
                "frame",
                "event",
                summary="TEST SUMMARY"
            )

            factory.return_value.update_calendar_event.assert_awaited_once_with(
                "frame",
                "event",
                summary="TEST SUMMARY"
            )

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_category_only_update(self, factory, auth):
        factory.return_value = AsyncMock()

        async with SkylightClient(CREDS) as client:
            await client.update_calendar_event(
                "frame",
                "event",
                category_ids=["1001"]
            )

            factory.return_value.update_calendar_event.assert_awaited_once_with(
                "frame",
                "event",
                category_ids=["1001"]
            )

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_combined_summary_and_category_update(self, factory, auth):
        factory.return_value = AsyncMock()

        expected_event = SimpleNamespace(id="event")

        factory.return_value.update_calendar_event.return_value = (
            expected_event
        )

        async with SkylightClient(CREDS) as client:
            client.health = Mock()

            result = await client.update_calendar_event(
                "frame",
                "event",
                summary="TEST SUMMARY",
                category_ids=["1002"]
            )

            factory.return_value.update_calendar_event.assert_awaited_once_with(
                "frame",
                "event",
                summary="TEST SUMMARY",
                category_ids=["1002"]
            )

            self.assertIs(result, expected_event)
            client.health.success.assert_called_once()
            client.health.failure.assert_not_called()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_combined_update_timeout_not_replayed(self, factory, auth):
        factory.return_value = AsyncMock()

        async def slow(*args, **kwargs):
            await asyncio.sleep(10)

        factory.return_value.update_calendar_event.side_effect = slow

        policy = RetryPolicy(
            skylight_timeout_seconds=0.01
        )

        async with SkylightClient(CREDS, policy) as client:
            client.health = Mock()

            with self.assertRaises(TimeoutError):
                await client.update_calendar_event(
                    "frame",
                    "event",
                    summary="TEST SUMMARY",
                    category_ids=["1003"]
                )

            with self.assertRaises(ReconnectCooldownError):
                await client.update_calendar_event(
                    "frame",
                    "event",
                    summary="TEST SUMMARY",
                    category_ids=["1003"]
                )

            factory.return_value.update_calendar_event.assert_awaited_once()
            factory.return_value.close.assert_awaited_once()
            client.health.failure.assert_called_once()
            client.health.success.assert_not_called()

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_combined_update_authentication_recovery(self, factory, auth):
        first = AsyncMock()
        second = AsyncMock()

        first.update_calendar_event.side_effect = (
            AuthenticationError("test")
        )

        second.update_calendar_event.return_value = (
            SimpleNamespace(id="event")
        )

        factory.side_effect = [first, second]

        async with SkylightClient(CREDS) as client:

            with patch("api_clients.monotonic", return_value=100):

                with self.assertRaises(AuthenticationError):
                    await client.update_calendar_event(
                        "frame",
                        "event",
                        summary="TEST SUMMARY",
                        category_ids=["1002"]
                    )

                with self.assertRaises(ReconnectCooldownError):
                    await client.update_calendar_event(
                        "frame",
                        "event",
                        summary="TEST SUMMARY",
                        category_ids=["1002"]
                    )

                first.update_calendar_event.assert_awaited_once()
                first.close.assert_awaited_once()

            with patch("api_clients.monotonic", return_value=400):

                result = await client.update_calendar_event(
                    "frame",
                    "event",
                    summary="UPDATED SUMMARY",
                    category_ids=["1003"]
                )

                self.assertEqual(result.id, "event")

                second.update_calendar_event.assert_awaited_once_with(
                    "frame",
                    "event",
                    summary="UPDATED SUMMARY",
                    category_ids=["1003"]
                )

            self.assertEqual(factory.call_count, 2)

    @patch("api_clients.PasswordAuth")
    @patch("api_clients.Skylight")
    async def test_combined_update_rate_limit(self, factory, auth):
        factory.return_value = AsyncMock()

        error = RuntimeError("Simulated rate limit")

        error.response = SimpleNamespace(
            status_code=429,
            headers={"Retry-After": "1200"}
        )

        factory.return_value.update_calendar_event.side_effect = error

        async with SkylightClient(CREDS) as client:

            with patch("api_clients.monotonic", return_value=100):

                with self.assertRaises(RuntimeError):
                    await client.update_calendar_event(
                        "frame",
                        "event",
                        summary="TEST SUMMARY",
                        category_ids=["1001"]
                    )

                self.assertEqual(
                    client._backoff.retry_at,
                    1300
                )

            with patch("api_clients.monotonic", return_value=1000):

                with self.assertRaises(ReconnectCooldownError):
                    await client.update_calendar_event(
                        "frame",
                        "event",
                        summary="TEST SUMMARY",
                        category_ids=["1001"]
                    )

            factory.return_value.update_calendar_event.assert_awaited_once()

if __name__ == "__main__":
    unittest.main(verbosity=2)
