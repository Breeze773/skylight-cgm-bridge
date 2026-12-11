"""In-memory end-to-end tests; no credentials or live API calls."""
import unittest
from contextlib import asynccontextmanager
from datetime import date, datetime, time, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock, patch
from zoneinfo import ZoneInfo

import main as bridge
from calendar_manager import OWNERSHIP_MARKER

TZ = ZoneInfo("America/Chicago")
DAY = date(2026, 12, 6)
NEXT_DAY = DAY + timedelta(days=1)


def local(hour, minute, day=DAY):
    return datetime.combine(day, time(hour, minute), tzinfo=TZ)


def make_event(event_id, day, categories, summary="TEST"):
    return SimpleNamespace(
        id=event_id,
        description=OWNERSHIP_MARKER,
        all_day=True,
        starts_at=datetime.combine(day, time.min, tzinfo=timezone.utc),
        category_ids=list(categories),
        category_id=None,
        summary=summary,
    )


class MemorySkylight:
    """Minimal fake remote API. The real CalendarManager uses this object."""

    def __init__(self, events=(), fail_first_update=False):
        self.events = {event.id: event for event in events}
        self.operations = []
        self.updates = []
        self.health = Mock()
        self.fail_first_update = fail_first_update
        self.next_id = 1

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        return False

    async def get_calendar_events(self, frame_id, **kwargs):
        start = date.fromisoformat(kwargs["date_min"])
        end = date.fromisoformat(kwargs["date_max"])
        return [event for event in self.events.values()
                if start <= event.starts_at.date() < end]

    async def create_calendar_event(self, frame_id, **kwargs):
        event_id = f"new-{self.next_id}"
        self.next_id += 1
        event = make_event(
            event_id, datetime.fromisoformat(kwargs["starts_at"]).date(),
            kwargs["category_ids"], kwargs["summary"],
        )
        event.description = kwargs["description"]
        event.all_day = kwargs["all_day"]
        self.events[event_id] = event
        self.operations.append(("create", event_id))
        return event

    async def update_calendar_event(self, frame_id, event_id, **kwargs):
        event = self.events[event_id]
        event.summary = kwargs.get("summary", event.summary)
        event.category_ids = list(kwargs.get("category_ids", event.category_ids))
        self.updates.append((event_id, event.summary, tuple(event.category_ids)))
        self.operations.append(("update", event_id))
        if self.fail_first_update:
            self.fail_first_update = False
            # Simulate a server-side update whose response was lost.
            raise TimeoutError("simulated lost response")
        return event

    async def delete_calendar_event(self, frame_id, event_id):
        del self.events[event_id]
        self.operations.append(("delete", event_id))


class TestColorEndToEnd(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.config = {
            "timezone": "America/Chicago",
            "poll_interval_seconds": 60,
            "dexcom": {"region": "us", "stale_after_minutes": 10},
            "skylight": {
                "frame_id": "test-frame",
                "category_ids": ["1000"],
                "event_title_prefix": "BG",
                "managed_since": DAY.isoformat(),
                "color_coding": {
                    "enabled": True,
                    "low_threshold": 70,
                    "high_threshold": 180,
                    "category_ids": {"low": "1001", "normal": "1002", "high": "1003"},
                },
            },
        }

    async def run_bridge(self, steps, events=(), fail_first_update=False):
        """Each step is (local clock time, fake glucose or error, reading age in minutes)."""
        clock = {"index": 0}
        fake = MemorySkylight(events, fail_first_update)
        dexcom = Mock()

        class FixedDateTime(datetime):
            @classmethod
            def now(cls, tz=None):
                current = steps[clock["index"]][0]
                return current.astimezone(tz) if tz else current.replace(tzinfo=None)

        def get_reading():
            now, value, age = steps[clock["index"]]
            if isinstance(value, Exception):
                raise value
            if value is None:
                return None
            return SimpleNamespace(
                value=value,
                datetime=now.astimezone(timezone.utc) - timedelta(minutes=age),
                trend_arrow="\u2192",
            )

        dexcom.get_current_glucose_reading.side_effect = get_reading

        @asynccontextmanager
        async def no_signals(stop_event):
            yield

        async def advance(stop_event, seconds):
            if clock["index"] + 1 == len(steps):
                stop_event.set()
            else:
                clock["index"] += 1

        with (
            patch("main.load_config", return_value=self.config),
            patch("main.load_credentials", return_value=Mock()),
            patch("main.DexcomClient", return_value=dexcom),
            patch("main.SkylightClient", return_value=fake),
            patch("main.HealthMonitor"),
            patch("main.log"),
            patch("main.shutdown_signals", new=no_signals),
            patch("main.wait_for_shutdown", new=advance),
            patch("main.datetime", new=FixedDateTime),
            patch("glucose_provider.datetime", new=FixedDateTime),
        ):
            # A guard against accidental infinite loops in the test harness.
            import asyncio
            await asyncio.wait_for(bridge.main(), timeout=5)

        self.assertEqual(dexcom.get_current_glucose_reading.call_count, len(steps))
        return fake

    async def test_transitions_stale_missing_error_and_shutdown(self):
        fake = await self.run_bridge([
            (local(12, 0), 135, 1),
            (local(12, 1), 135, 2),  # Same reading and timestamp: no update.
            (local(12, 2), 181, 1),
            (local(12, 3), 70, 1),
            (local(12, 4), 135, 10),
            (local(12, 5), None, 0),
            (local(12, 6), OSError("test"), 0),  # Same unavailable state.
            (local(12, 7), 180, 1),
        ])
        self.assertEqual([u[2] for u in fake.updates], [
            ("1002",), ("1003",), ("1001",), ("1000",),
            ("1000",), ("1002",), ("1000",),
        ])
        self.assertEqual(fake.updates[3][1], "BG: STALE - Check Dexcom")
        self.assertEqual(fake.updates[4][1], "BG: Data unavailable")
        self.assertEqual(fake.updates[-1][1], "BG: Bridge stopped")
        self.assertEqual(len({u[0] for u in fake.updates}), 1)
        self.assertEqual(len(fake.events), 1)

    async def test_restart_recovers_existing_colored_event(self):
        event = make_event("existing", DAY, ["1003"])
        fake = await self.run_bridge([(local(12, 0), 135, 1)], [event])
        self.assertNotIn("create", [op[0] for op in fake.operations])
        self.assertEqual(fake.updates[0][0], "existing")
        self.assertEqual(fake.updates[0][2], ("1002",))

    async def test_disabled_recovers_colored_event_and_restores_default(self):
        self.config["skylight"]["color_coding"]["enabled"] = False
        event = make_event("existing", DAY, ["1003"])
        fake = await self.run_bridge([(local(12, 0), 181, 1)], [event])
        self.assertNotIn("create", [op[0] for op in fake.operations])
        self.assertEqual(fake.updates[0][0], "existing")
        self.assertIn("181 mg/dL", fake.updates[0][1])
        self.assertTrue(all(u[2] == ("1000",) for u in fake.updates))

    async def test_legacy_config_keeps_default_category(self):
        del self.config["skylight"]["color_coding"]
        fake = await self.run_bridge([(local(12, 0), 181, 1)])
        self.assertIn("181 mg/dL", fake.updates[0][1])
        self.assertTrue(all(u[2] == ("1000",) for u in fake.updates))
        self.assertEqual(len(fake.events), 1)

    async def test_midnight_creates_new_event_before_deleting_colored_old_event(self):
        fake = await self.run_bridge([
            (local(23, 59), 181, 1),
            (local(0, 1, NEXT_DAY), 181, 2),
            (local(0, 3, NEXT_DAY), 135, 1),
        ])
        self.assertEqual(list(fake.events), ["new-2"])
        self.assertLess(fake.operations.index(("create", "new-2")),
                        fake.operations.index(("delete", "new-1")))
        self.assertEqual(fake.updates[0][2], ("1003",))
        self.assertEqual(fake.updates[1], (
            "new-2", "BG: Waiting for today's reading", ("1000",),
        ))
        self.assertEqual(fake.updates[2][2], ("1002",))
        self.assertEqual(fake.updates[-1][2], ("1000",))

    async def test_uncertain_update_recovers_same_event(self):
        fake = await self.run_bridge([
            (local(12, 0), 181, 1),
            (local(12, 1), 135, 1),
        ], fail_first_update=True)
        self.assertEqual([op for op in fake.operations if op[0] == "create"],
                         [("create", "new-1")])
        self.assertEqual([u[2] for u in fake.updates],
                         [("1003",), ("1002",), ("1000",)])
        self.assertTrue(all(u[0] == "new-1" for u in fake.updates))


if __name__ == "__main__":
    unittest.main(verbosity=2)
