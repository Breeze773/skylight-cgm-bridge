
import asyncio
import logging
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from pydexcom import Dexcom
from pyskylight import PasswordAuth, Skylight

from glucose_provider import format_glucose_display

from tests.integration.credential_utils import (
    live_tests_enabled,
    get_dexcom_credentials,
    get_dexcom_region,
    get_skylight_credentials,
    get_skylight_frame_id,
)


TIMEZONE = "America/Chicago"
STALE_AFTER_MINUTES = 10

COLOR_CODING = {
    "enabled": True,
    "low_threshold": 70,
    "high_threshold": 180,
}


@unittest.skipUnless(
    live_tests_enabled(),
    "Live integration tests are disabled"
)
class TestCrossProviderIntegration(
    unittest.IsolatedAsyncioTestCase
):

    async def test_read_only_glucose_pipeline(self):
        """Validate glucose formatting and calendar connectivity."""

        username, password = get_dexcom_credentials()
        region = get_dexcom_region()

        email, skylight_password = get_skylight_credentials()
        frame_id = get_skylight_frame_id()

        tz = ZoneInfo(TIMEZONE)

        def retrieve_reading():
            dexcom = Dexcom(
                username=username,
                password=password,
                region=region
            )

            return dexcom.get_current_glucose_reading()

        previous_log_level = logging.root.manager.disable

        try:
            logging.disable(logging.CRITICAL)

            with open(os.devnull, "w") as output:
                with redirect_stdout(output), redirect_stderr(output):

                    reading = await asyncio.to_thread(
                        retrieve_reading
                    )

                    display = format_glucose_display(
                        reading=reading,
                        now=datetime.now(timezone.utc),
                        tz=tz,
                        prefix="BG",
                        stale_after_minutes=STALE_AFTER_MINUTES,
                        color_coding=COLOR_CODING
                    )

                    today = datetime.now(tz).date()
                    tomorrow = today + timedelta(days=1)

                    async with asyncio.timeout(60):
                        async with Skylight(
                            PasswordAuth(
                                email,
                                skylight_password
                            )
                        ) as skylight:

                            events = await skylight.get_calendar_events(
                                frame_id,
                                date_min=today.isoformat(),
                                date_max=tomorrow.isoformat(),
                                timezone=TIMEZONE
                            )

        except Exception as error:
            raise AssertionError(
                "Cross-provider integration failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)

        self.assertTrue(
            reading is not None,
            "No glucose reading available"
        )

        self.assertTrue(
            display.classification in (
                "low", "normal", "high"
            ),
            "No valid current glucose classification"
        )

        self.assertTrue(
            display.summary.startswith("BG "),
            "Invalid glucose summary"
        )

        self.assertTrue(
            "mg/dL" in display.summary,
            "Glucose units missing from summary"
        )

        value = reading.value

        if value <= COLOR_CODING["low_threshold"]:
            expected_classification = "low"

        elif value > COLOR_CODING["high_threshold"]:
            expected_classification = "high"

        else:
            expected_classification = "normal"

        self.assertTrue(
            display.classification == expected_classification,
            "Glucose classification mismatch"
        )

        self.assertTrue(
            isinstance(events, list),
            "Invalid Skylight calendar response"
        )


if __name__ == "__main__":
    unittest.main(verbosity=2)
