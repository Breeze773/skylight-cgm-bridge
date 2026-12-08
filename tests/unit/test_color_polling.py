
import unittest

from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

from glucose_provider import GlucoseDisplay

from main import (
    BridgeState,
    select_category_ids,
    retrieve_glucose_display,
    update_calendar_display,
    prepare_calendar_day,
)


class TestColorPolling(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.skylight = AsyncMock()

        self.state = BridgeState(
            event_id="event"
        )

        self.config = {
            "category_ids": ["1000"],
            "event_title_prefix": "BG",
            "color_coding": {
                "enabled": True,
                "low_threshold": 70,
                "high_threshold": 180,
                "category_ids": {
                    "low": "1001",
                    "normal": "1002",
                    "high": "1003",
                }
            }
        }

    async def apply_display(self, summary, classification):
        return await update_calendar_display(
            skylight=self.skylight,
            frame_id="frame",
            state=self.state,
            display=GlucoseDisplay(
                summary=summary,
                classification=classification
            ),
            skylight_config=self.config
        )

    def test_category_selection(self):
        cases = [
            ("low", ["1001"]),
            ("normal", ["1002"]),
            ("high", ["1003"]),
            ("fallback", ["1000"]),
            ("unknown", ["1000"]),
        ]

        for classification, expected in cases:
            with self.subTest(classification=classification):
                self.assertEqual(
                    select_category_ids(
                        classification, self.config
                    ),
                    expected
                )

    def test_legacy_configuration(self):
        del self.config["color_coding"]

        self.assertEqual(
            select_category_ids("high", self.config),
            ["1000"]
        )

    def test_disabled_color_coding(self):
        self.config["color_coding"]["enabled"] = False

        self.assertEqual(
            select_category_ids("high", self.config),
            ["1000"]
        )

    async def test_first_update(self):
        result = await self.apply_display(
            "TEST NORMAL", "normal"
        )

        self.assertTrue(result)

        self.skylight.update_calendar_event.assert_awaited_once_with(
            "frame",
            "event",
            summary="TEST NORMAL",
            category_ids=["1002"]
        )

        self.assertEqual(
            self.state.last_summary,
            "TEST NORMAL"
        )

        self.assertEqual(
            self.state.last_category_ids,
            ("1002",)
        )

    async def test_unchanged_display_skips_update(self):
        await self.apply_display("TEST NORMAL", "normal")

        result = await self.apply_display(
            "TEST NORMAL", "normal"
        )

        self.assertFalse(result)

        self.skylight.update_calendar_event.assert_awaited_once()

    async def test_summary_only_change(self):
        await self.apply_display("TEST FIRST", "normal")
        await self.apply_display("TEST SECOND", "normal")

        self.assertEqual(
            self.skylight.update_calendar_event.await_count,
            2
        )

    async def test_category_only_change(self):
        await self.apply_display("TEST SUMMARY", "normal")
        await self.apply_display("TEST SUMMARY", "high")

        self.assertEqual(
            self.skylight.update_calendar_event.await_count,
            2
        )

        self.assertEqual(
            self.state.last_category_ids,
            ("1003",)
        )

    async def test_color_transitions(self):
        for classification in (
            "normal", "high", "normal", "low"
        ):
            await self.apply_display(
                f"TEST {classification}",
                classification
            )

        calls = (
            self.skylight.update_calendar_event
            .await_args_list
        )

        self.assertEqual(
            [call.kwargs["category_ids"] for call in calls],
            [["1002"], ["1003"], ["1002"], ["1001"]]
        )

        # Every update targets the same event.
        self.assertTrue(
            all(call.args == ("frame", "event") for call in calls)
        )

    async def test_stale_reading_restores_fallback(self):
        await self.apply_display("TEST NORMAL", "normal")

        await self.apply_display(
            "BG: STALE - Check Dexcom",
            "fallback"
        )

        self.skylight.update_calendar_event.assert_awaited_with(
            "frame",
            "event",
            summary="BG: STALE - Check Dexcom",
            category_ids=["1000"]
        )

    async def test_disabled_coding_restores_fallback(self):
        await self.apply_display("TEST HIGH", "high")

        self.config["color_coding"]["enabled"] = False

        await self.apply_display("TEST HIGH", "high")

        self.assertEqual(
            self.state.last_category_ids,
            ("1000",)
        )

        self.skylight.update_calendar_event.assert_awaited_with(
            "frame",
            "event",
            summary="TEST HIGH",
            category_ids=["1000"]
        )

    async def test_failed_update_forces_rediscovery(self):
        await self.apply_display("TEST NORMAL", "normal")

        self.skylight.update_calendar_event.side_effect = (
            TimeoutError()
        )

        with self.assertRaises(TimeoutError):
            await self.apply_display("TEST HIGH", "high")

        self.assertIsNone(self.state.event_id)
        self.assertIsNone(self.state.last_summary)
        self.assertIsNone(self.state.last_category_ids)

    async def test_rollover_resets_category_state(self):
        today = date(2026, 12, 6)
        tomorrow = date(2026, 12, 7)

        self.state.day = today
        self.state.last_summary = "TEST NORMAL"
        self.state.last_category_ids = ("1002",)

        manager = SimpleNamespace(
            ensure_event=AsyncMock(
                return_value=SimpleNamespace(id="new-event")
            ),
            cleanup_expired_events=AsyncMock(
                return_value=["event"]
            )
        )

        await prepare_calendar_day(
            manager,
            self.state,
            tomorrow,
            today,
            "BG"
        )

        self.assertEqual(
            self.state.event_id,
            "new-event"
        )

        self.assertIsNone(self.state.last_summary)
        self.assertIsNone(self.state.last_category_ids)

    @patch("main.get_glucose_display")
    async def test_successful_retrieval(self, provider):
        expected = GlucoseDisplay(
            summary="TEST HIGH",
            classification="high"
        )

        provider.return_value = expected

        dexcom = Mock()
        config = {"skylight": self.config}
        tz = ZoneInfo("America/Chicago")

        result = await retrieve_glucose_display(
            dexcom, config, tz
        )

        self.assertIs(result, expected)

        provider.assert_called_once_with(
            dexcom, config, tz
        )

    @patch("main.get_glucose_display")
    async def test_failed_retrieval_uses_fallback(self, provider):
        provider.side_effect = OSError()

        display = await retrieve_glucose_display(
            Mock(),
            {"skylight": self.config},
            ZoneInfo("America/Chicago")
        )

        self.assertEqual(
            display.summary,
            "BG: Data unavailable"
        )

        self.assertEqual(
            display.classification,
            "fallback"
        )

        await update_calendar_display(
            self.skylight,
            "frame",
            self.state,
            display,
            self.config
        )

        self.skylight.update_calendar_event.assert_awaited_once_with(
            "frame",
            "event",
            summary="BG: Data unavailable",
            category_ids=["1000"]
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
