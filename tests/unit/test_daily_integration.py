import unittest

from datetime import date, datetime
from types import SimpleNamespace
from unittest.mock import AsyncMock
from zoneinfo import ZoneInfo

from main import (
    BridgeState,
    prepare_calendar_day,
    seconds_until_next_poll,
)
from glucose_provider import format_glucose_summary

TZ = ZoneInfo("America/Chicago")


class TestMidnightScheduling(unittest.TestCase):
    def test_normal_poll_interval(self):
        now = datetime(2026, 12, 6, 12, 0, tzinfo=TZ)
        self.assertEqual(seconds_until_next_poll(TZ, 60, now), 60)

    def test_wake_at_midnight(self):
        now = datetime(2026, 12, 6, 23, 59, 45, tzinfo=TZ)
        self.assertEqual(seconds_until_next_poll(TZ, 60, now), 15)

    def test_spring_dst_day(self):
        now = datetime(2026, 3, 8, 0, 0, tzinfo=TZ)
        self.assertEqual(seconds_until_next_poll(TZ, 100000, now), 23 * 3600)

    def test_fall_dst_day(self):
        now = datetime(2026, 11, 1, 0, 0, tzinfo=TZ)
        self.assertEqual(seconds_until_next_poll(TZ, 100000, now), 25 * 3600)


class TestGlucoseFormatting(unittest.TestCase):
    def format_reading(self, reading, now):
        return format_glucose_summary(
            reading=reading,
            now=now,
            tz=TZ,
            prefix="BG",
            stale_after_minutes=10,
        )

    def test_current_reading(self):
        reading = SimpleNamespace(
            value=125,
            trend_arrow="→",
            datetime=datetime(2026, 12, 6, 12, 0, tzinfo=TZ),
        )
        now = datetime(2026, 12, 6, 12, 2, tzinfo=TZ)
        self.assertEqual(self.format_reading(reading, now), "BG 125 mg/dL → | 12:00 PM")

    def test_previous_day_reading(self):
        reading = SimpleNamespace(
            value=125,
            trend_arrow="→",
            datetime=datetime(2026, 12, 6, 23, 58, tzinfo=TZ),
        )
        now = datetime(2026, 12, 7, 0, 1, tzinfo=TZ)
        self.assertEqual(self.format_reading(reading, now), "BG: Waiting for today's reading")

    def test_stale_reading(self):
        reading = SimpleNamespace(
            value=125,
            trend_arrow="→",
            datetime=datetime(2026, 12, 6, 12, 0, tzinfo=TZ),
        )
        now = datetime(2026, 12, 6, 12, 15, tzinfo=TZ)
        self.assertEqual(self.format_reading(reading, now), "BG: STALE - Check Dexcom")

    def test_missing_reading(self):
        now = datetime(2026, 12, 6, 12, 0, tzinfo=TZ)
        self.assertEqual(self.format_reading(None, now), "BG: Data unavailable")


class TestCalendarIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_daily_rollover(self):
        today = date(2026, 12, 6)
        tomorrow = date(2026, 12, 7)
        manager = SimpleNamespace(
            ensure_event=AsyncMock(side_effect=[
                SimpleNamespace(id="100"),
                SimpleNamespace(id="200"),
            ]),
            cleanup_expired_events=AsyncMock(side_effect=[[], ["100"]]),
        )
        state = BridgeState()
        await prepare_calendar_day(manager, state, today, today, "BG")
        self.assertEqual(state.event_id, "100")

        await prepare_calendar_day(manager, state, today, today, "BG")
        self.assertEqual(manager.ensure_event.await_count, 1)
        self.assertEqual(manager.cleanup_expired_events.await_count, 1)

        state.last_summary = "Old reading"
        await prepare_calendar_day(manager, state, tomorrow, today, "BG")
        self.assertEqual(state.day, tomorrow)
        self.assertEqual(state.event_id, "200")
        self.assertIsNone(state.last_summary)
        self.assertEqual(state.cleaned_day, tomorrow)
        self.assertEqual(manager.ensure_event.await_count, 2)
        self.assertEqual(manager.cleanup_expired_events.await_count, 2)

    async def test_cleanup_retry(self):
        today = date(2026, 12, 6)
        manager = SimpleNamespace(
            ensure_event=AsyncMock(return_value=SimpleNamespace(id="100")),
            cleanup_expired_events=AsyncMock(side_effect=[RuntimeError("Test failure"), []]),
        )
        state = BridgeState()
        await prepare_calendar_day(manager, state, today, today, "BG")
        self.assertIsNone(state.cleaned_day)

        await prepare_calendar_day(manager, state, today, today, "BG")
        self.assertEqual(state.cleaned_day, today)
        self.assertEqual(manager.ensure_event.await_count, 1)
        self.assertEqual(manager.cleanup_expired_events.await_count, 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
