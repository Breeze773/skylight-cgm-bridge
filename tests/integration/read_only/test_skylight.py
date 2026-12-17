import asyncio
import logging
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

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
class TestSkylightIntegration(
    unittest.IsolatedAsyncioTestCase
):

    async def test_get_calendar_events(self):
        """Retrieve calendar events without modifying them."""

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
                                timezone=TIMEZONE
                            )

        except Exception as error:
            raise AssertionError(
                "Skylight API request failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)

        self.assertTrue(
            isinstance(events, list),
            "Expected a list of calendar events"
        )

        for event in events:
            self.assertTrue(
                bool(getattr(event, "id", None)),
                "Calendar event has no ID"
            )

            self.assertTrue(
                hasattr(event, "summary"),
                "Calendar event has no summary field"
            )

            self.assertTrue(
                hasattr(event, "all_day"),
                "Calendar event has no all_day field"
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
