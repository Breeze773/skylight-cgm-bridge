import asyncio
import logging
import os
import unittest

from contextlib import redirect_stdout, redirect_stderr
from datetime import datetime, time, timedelta, timezone
from uuid import uuid4
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

from tests.integration.credential_utils import (
    get_skylight_credentials,
)

from tests.integration.skylight_test_utils import (
    write_tests_enabled,
    get_write_frame_id,
    find_owned_event,
)


TIMEZONE = "America/Chicago"


@unittest.skipUnless(
    write_tests_enabled(),
    "Live calendar write tests are disabled"
)
class TestSkylightUpdateIntegration(
    unittest.IsolatedAsyncioTestCase
):

    async def test_update_calendar_event(self):
        """Create, update, verify and delete a test event."""

        frame_id = get_write_frame_id()
        email, password = get_skylight_credentials()

        run_id = uuid4().hex

        marker = (
            f"managed-by: skylight-cgm-integration-test:{run_id}"
        )

        original_summary = f"TEST ONLY - Original - {run_id}"
        updated_summary = f"TEST ONLY - Updated - {run_id}"

        day = (
            datetime.now(ZoneInfo(TIMEZONE)).date()
            + timedelta(days=1)
        )

        next_day = day + timedelta(days=1)

        starts_at = datetime.combine(
            day, time.min, tzinfo=timezone.utc
        ).isoformat()

        ends_at = datetime.combine(
            next_day, time.min, tzinfo=timezone.utc
        ).isoformat()

        event_id = None
        previous_log_level = logging.root.manager.disable

        try:
            logging.disable(logging.CRITICAL)

            with open(os.devnull, "w") as output:
                with redirect_stdout(output), redirect_stderr(output):

                    async with Skylight(
                        PasswordAuth(email, password)
                    ) as skylight:

                        async def find_event():
                            return await find_owned_event(
                                skylight,
                                frame_id,
                                day,
                                next_day,
                                TIMEZONE,
                                marker,
                                expected_id=event_id
                            )

                        try:
                            # Create temporary test event.
                            async with asyncio.timeout(30):
                                created = (
                                    await skylight.create_calendar_event(
                                        frame_id,
                                        summary=original_summary,
                                        description=marker,
                                        starts_at=starts_at,
                                        ends_at=ends_at,
                                        all_day=True,
                                        timezone=TIMEZONE,
                                        category_ids=[],
                                        kind="standard"
                                    )
                                )

                            self.assertTrue(
                                bool(created.id),
                                "Created event has no ID"
                            )

                            event_id = str(created.id)

                            # Verify ownership before modifying.
                            event = await find_event()

                            self.assertIsNotNone(
                                event,
                                "Created test event not found"
                            )

                            self.assertTrue(
                                event.summary == original_summary,
                                "Original summary mismatch"
                            )

                            # Update the event.
                            async with asyncio.timeout(30):
                                await skylight.update_calendar_event(
                                    frame_id,
                                    event_id,
                                    summary=updated_summary
                                )

                            # Verify persisted state.
                            updated = await find_event()

                            self.assertIsNotNone(
                                updated,
                                "Updated test event not found"
                            )

                            self.assertTrue(
                                str(updated.id) == event_id,
                                "Event ID changed after update"
                            )

                            self.assertTrue(
                                updated.summary == updated_summary,
                                "Updated summary did not persist"
                            )

                            self.assertTrue(
                                updated.all_day,
                                "All-day property changed"
                            )

                        finally:
                            # Cleanup even after assertion or API failure.
                            # Search by exact marker, including when a
                            # create request succeeded but its response
                            # was lost.
                            owned_event = await find_event()

                            if owned_event is not None:

                                async with asyncio.timeout(30):
                                    await skylight.delete_calendar_event(
                                        frame_id,
                                        str(owned_event.id)
                                    )

                                remaining = await find_event()

                                self.assertIsNone(
                                    remaining,
                                    "Test event cleanup failed"
                                )

                            elif event_id is not None:
                                raise RuntimeError(
                                    "Unable to verify test event for cleanup"
                                )

        except Exception as error:
            raise AssertionError(
                "Skylight update integration failed: "
                f"{type(error).__name__}"
            ) from None

        finally:
            logging.disable(previous_log_level)


if __name__ == "__main__":
    unittest.main(verbosity=2)
