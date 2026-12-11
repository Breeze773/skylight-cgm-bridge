
import unittest

from datetime import date, datetime, time, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock

from calendar_manager import (
    CalendarManager,
    OWNERSHIP_MARKER,
)
from config_loader import get_recognized_category_sets


class TestCalendarOwnership(unittest.IsolatedAsyncioTestCase):

    def setUp(self):
        self.today = date(2026, 12, 7)
        self.yesterday = date(2026, 12, 6)

        self.skylight = AsyncMock()

        self.config = {
            "category_ids": ["1000"],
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

        self.manager = self.make_manager()

    def make_manager(self):
        return CalendarManager(
            skylight=self.skylight,
            frame_id="frame",
            timezone_name="America/Chicago",
            category_ids=self.config["category_ids"],
            recognized_category_sets=(
                get_recognized_category_sets(self.config)
            )
        )

    def make_event(
        self,
        category_ids=None,
        day=None,
        event_id="event",
        description=OWNERSHIP_MARKER,
        all_day=True
    ):
        return SimpleNamespace(
            id=event_id,
            description=description,
            all_day=all_day,
            starts_at=datetime.combine(
                day or self.today,
                time.min,
                tzinfo=timezone.utc
            ),
            category_ids=(
                ["1000"] if category_ids is None
                else category_ids
            ),
            category_id=None
        )

    async def test_recover_all_current_categories(self):
        for category in ("1000", "1001", "1002", "1003"):
            with self.subTest(category=category):
                event = self.make_event([category])

                self.skylight.get_calendar_events.return_value = [
                    event
                ]

                result = await self.manager.ensure_event(
                    self.today, "BG: Waiting for reading"
                )

                self.assertIs(result, event)

        self.skylight.create_calendar_event.assert_not_awaited()

    async def test_unrelated_event_ignored(self):
        event = self.make_event(
            ["1002"],
            description="Family calendar event"
        )

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        self.assertIsNone(
            await self.manager.find_event(self.today)
        )

        self.skylight.delete_calendar_event.assert_not_awaited()

    async def test_unknown_category_rejected(self):
        event = self.make_event(["9999"])

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        with self.assertRaisesRegex(
            RuntimeError, "category mismatch"
        ):
            await self.manager.ensure_event(
                self.today, "TEST"
            )

        self.skylight.create_calendar_event.assert_not_awaited()

    def test_mixed_category_assignment_rejected(self):
        event = self.make_event(["1002", "9999"])

        with self.assertRaisesRegex(
            RuntimeError, "category mismatch"
        ):
            self.manager.validate_event(event, self.today)

    def test_multiple_color_categories_rejected(self):
        event = self.make_event(["1001", "1002"])

        with self.assertRaisesRegex(
            RuntimeError, "category mismatch"
        ):
            self.manager.validate_event(event, self.today)

    def test_wrong_ownership_marker_rejected(self):
        event = self.make_event(
            ["1002"],
            description="Not a managed event"
        )

        with self.assertRaisesRegex(
            RuntimeError, "Ownership marker mismatch"
        ):
            self.manager.validate_event(event, self.today)

    def test_non_all_day_event_rejected(self):
        event = self.make_event(
            ["1002"], all_day=False
        )

        with self.assertRaisesRegex(
            RuntimeError, "not all-day"
        ):
            self.manager.validate_event(event, self.today)

    def test_wrong_date_rejected(self):
        event = self.make_event(
            ["1002"], day=self.yesterday
        )

        with self.assertRaisesRegex(
            RuntimeError, "date mismatch"
        ):
            self.manager.validate_event(event, self.today)

    async def test_duplicate_managed_events_rejected(self):
        self.skylight.get_calendar_events.return_value = [
            self.make_event(["1001"], event_id="first"),
            self.make_event(["1003"], event_id="second"),
        ]

        with self.assertRaisesRegex(
            RuntimeError, "Multiple managed events"
        ):
            await self.manager.ensure_event(
                self.today, "TEST"
            )

        self.skylight.create_calendar_event.assert_not_awaited()

    async def test_new_event_uses_default_category(self):
        event = self.make_event()

        self.skylight.get_calendar_events.side_effect = [
            [],
            [event]
        ]

        self.skylight.create_calendar_event.return_value = (
            event
        )

        result = await self.manager.ensure_event(
            self.today, "BG: Waiting for reading"
        )

        self.assertIs(result, event)

        kwargs = (
            self.skylight.create_calendar_event
            .await_args.kwargs
        )

        self.assertEqual(kwargs["category_ids"], ["1000"])
        self.assertEqual(kwargs["description"], OWNERSHIP_MARKER)
        self.assertTrue(kwargs["all_day"])

    async def test_cleanup_all_color_categories(self):
        for category in ("1000", "1001", "1002", "1003"):
            with self.subTest(category=category):
                self.skylight.reset_mock()

                expired = self.make_event(
                    [category],
                    day=self.yesterday
                )

                self.skylight.get_calendar_events.side_effect = [
                    [expired],  # Historical discovery.
                    [expired],  # Verify before deletion.
                    [],         # Verify after deletion.
                ]

                deleted = await self.manager.cleanup_expired_events(
                    current_day=self.today,
                    managed_since=self.yesterday
                )

                self.assertEqual(deleted, ["event"])

                self.skylight.delete_calendar_event.assert_awaited_once_with(
                    "frame", "event"
                )

    async def test_cleanup_protects_unrelated_events(self):
        unrelated = self.make_event(
            ["1003"],
            day=self.yesterday,
            description="Unrelated event"
        )

        self.skylight.get_calendar_events.return_value = [
            unrelated
        ]

        result = await self.manager.cleanup_expired_events(
            current_day=self.today,
            managed_since=self.yesterday
        )

        self.assertEqual(result, [])
        self.skylight.delete_calendar_event.assert_not_awaited()

    async def test_cleanup_protects_current_event(self):
        current = self.make_event(["1002"])

        self.skylight.get_calendar_events.return_value = [
            current
        ]

        result = await self.manager.cleanup_expired_events(
            current_day=self.today,
            managed_since=self.yesterday
        )

        self.assertEqual(result, [])
        self.skylight.delete_calendar_event.assert_not_awaited()

    async def test_disabled_color_recovery(self):
        self.config["color_coding"]["enabled"] = False
        manager = self.make_manager()

        event = self.make_event(["1003"])

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        result = await manager.ensure_event(
            self.today, "TEST"
        )

        self.assertIs(result, event)
        self.skylight.create_calendar_event.assert_not_awaited()

    async def test_changed_category_recovery(self):
        self.config["color_coding"]["category_ids"]["high"] = (
            "2003"
        )

        self.config["recovery_category_sets"] = [
            ["1003"]
        ]

        manager = self.make_manager()
        event = self.make_event(["1003"])

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        result = await manager.ensure_event(
            self.today, "TEST"
        )

        self.assertIs(result, event)
        self.skylight.create_calendar_event.assert_not_awaited()

    async def test_removed_color_config_with_recovery(self):
        del self.config["color_coding"]

        self.config["recovery_category_sets"] = [
            ["1001"],
            ["1002"],
            ["1003"]
        ]

        manager = self.make_manager()
        event = self.make_event(["1002"])

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        result = await manager.ensure_event(
            self.today, "TEST"
        )

        self.assertIs(result, event)

    async def test_legacy_manager_compatibility(self):
        manager = CalendarManager(
            skylight=self.skylight,
            frame_id="frame",
            timezone_name="America/Chicago",
            category_ids=["1000"]
        )

        event = self.make_event()

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        self.assertIs(
            await manager.find_event(self.today),
            event
        )

    async def test_delete_rejects_wrong_event_id(self):
        event = self.make_event(["1003"])

        self.skylight.get_calendar_events.return_value = [
            event
        ]

        with self.assertRaisesRegex(
            RuntimeError, "Event ID mismatch"
        ):
            await self.manager.delete_event(
                self.today, "wrong-id"
            )

        self.skylight.delete_calendar_event.assert_not_awaited()

    async def test_historical_duplicates_prevent_cleanup(self):
        self.skylight.get_calendar_events.return_value = [
            self.make_event(
                ["1001"],
                day=self.yesterday,
                event_id="first"
            ),
            self.make_event(
                ["1003"],
                day=self.yesterday,
                event_id="second"
            ),
        ]

        with self.assertRaisesRegex(
            RuntimeError, "Multiple managed events"
        ):
            await self.manager.cleanup_expired_events(
                current_day=self.today,
                managed_since=self.yesterday
            )

        self.skylight.delete_calendar_event.assert_not_awaited()


if __name__ == "__main__":
    unittest.main(verbosity=2)
