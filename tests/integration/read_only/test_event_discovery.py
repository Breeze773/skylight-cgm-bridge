
import asyncio
import logging
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

from calendar_manager import (
    OWNERSHIP_MARKER,
    get_category_ids,
)

from tests.integration.credential_utils import (
    live_tests_enabled,
    get_skylight_credentials,
    get_skylight_frame_id,
)


TIMEZONE = "America/Chicago"


@unittest.skipUnless(
    live_tests_enabled(),
    "Live integration tests are disabled"
)
class TestEventDiscoveryIntegration(
    unittest.IsolatedAsyncioTestCase
):

    async def test_discover_managed_event(self):
        """Discover today's managed event without modifying it."""

        email, password = get_skylight_credentials()
        frame_id = get_skylight_frame_id()

        today = datetime.now(ZoneInfo(TIMEZONE)).date()
        tomorrow = today + timedelta(days=1)

        previous_log_level = logging.root.manager.disable

        try:
            logging.disable(logging.CRITICAL)

            with open(os.devnull, "w") as output:
                with redirect_stdout(output), redirect_stderr(output):
                    async with asyncio.timeout(60):
                        async with Skylight(
                            PasswordAuth(email, password)
                        ) as skylight:

                            events = await skylight.get_calendar_events(
                                frame_id,
                                date_min=today.isoformat(),
                                date_max=tomorrow.isoformat(),
                                timezone=TIMEZONE,
                                include=["categories"]
                            )

        except Exception as error:
            raise AssertionError(
                "Event discovery failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)

        managed_events = [
            event for event in events
            if event.description == OWNERSHIP_MARKER
        ]

        self.assertEqual(
            len(managed_events),
            1,
            "Expected exactly one managed calendar event"
        )

        managed = managed_events[0]

        self.assertTrue(
            bool(managed.id),
            "Managed event has no ID"
        )

        self.assertTrue(
            managed.all_day is True,
            "Managed event is not all-day"
        )

        self.assertTrue(
            managed.starts_at is not None,
            "Managed event has no start date"
        )

        self.assertTrue(
            managed.starts_at.date() == today,
            "Managed event has an unexpected start date"
        )

        self.assertTrue(
            bool(get_category_ids(managed)),
            "Managed event has no assigned category"
        )

        self.assertTrue(
            bool(managed.summary),
            "Managed event has no summary"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
