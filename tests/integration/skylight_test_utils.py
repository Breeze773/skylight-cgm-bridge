
import asyncio
import os

from tests.integration.credential_utils import (
    TestConfigurationError,
    live_tests_enabled,
    require_live_tests,
    require_env,
    get_skylight_frame_id,
)


def write_tests_enabled():
    return (
        live_tests_enabled()
        and os.getenv("CGM_ALLOW_TEST_WRITES") == "1"
    )


def get_write_frame_id():
    require_live_tests()

    if not write_tests_enabled():
        raise TestConfigurationError(
            "Calendar write testing is not enabled."
        )

    frame_id = require_env(
        "CGM_TEST_SKYLIGHT_WRITE_FRAME_ID"
    ).strip()

    protected_frame_id = get_skylight_frame_id().strip()

    if frame_id == protected_frame_id:
        raise TestConfigurationError(
            "Write-test frame must not be the protected frame."
        )

    return frame_id


async def find_owned_event(
    skylight,
    frame_id,
    day,
    next_day,
    timezone,
    marker,
    expected_id=None
):
    async with asyncio.timeout(30):
        events = await skylight.get_calendar_events(
            frame_id,
            date_min=day.isoformat(),
            date_max=next_day.isoformat(),
            timezone=timezone
        )

    matches = [
        event for event in events
        if getattr(event, "description", None) == marker
    ]

    if len(matches) > 1:
        raise RuntimeError(
            "Multiple events have the test ownership marker."
        )

    if not matches:
        return None

    event = matches[0]

    if expected_id is not None:
        if str(event.id) != str(expected_id):
            raise RuntimeError(
                "Test event ID mismatch."
            )

    return event
