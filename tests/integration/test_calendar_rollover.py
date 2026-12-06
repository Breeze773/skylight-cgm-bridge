
import asyncio
import json
from datetime import date, datetime, timedelta
from getpass import getpass
from pathlib import Path
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

from calendar_manager import (
    CalendarManager,
    OWNERSHIP_MARKER,
    get_category_ids
)

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.json"

TEST_MARKER = "managed-by: skylight-cgm-bridge-rollover-test"


async def main():
    with CONFIG_PATH.open(encoding="utf-8") as file:
        config = json.load(file)

    timezone_name = config["timezone"]
    tz = ZoneInfo(timezone_name)

    today = datetime.now(tz).date()
    tomorrow = today + timedelta(days=1)

    frame_id = config["skylight"]["frame_id"]
    original_id = config["skylight"]["event_id"]

    original_day = date.fromisoformat(
        config["skylight"]["event_date"]
    )

    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    async with Skylight(
        PasswordAuth(email, password)
    ) as skylight:

        # Retrieve our actual glucose event as a template.
        original_events = await skylight.get_calendar_events(
            frame_id,
            date_min=original_day.isoformat(),
            date_max=(
                original_day + timedelta(days=1)
            ).isoformat(),
            timezone=timezone_name,
            include=["categories"]
        )

        original = next(
            (
                event for event in original_events
                if str(event.id) == str(original_id)
            ),
            None
        )

        if original is None:
            raise RuntimeError("Original event not found.")

        if original.description != OWNERSHIP_MARKER:
            raise RuntimeError(
                "Original event ownership mismatch."
            )

        category_ids = get_category_ids(original)

        print(f"\nOriginal event ID: {original.id}")
        print(f"Starts at:         {original.starts_at}")
        print(f"Ends at:           {original.ends_at}")
        print(f"Category IDs:      {category_ids}")

        manager = CalendarManager(
            skylight,
            frame_id,
            timezone_name,
            category_ids,
            marker=TEST_MARKER
        )

        # Step 1: Create today's test event.
        print("\nCreating today's test event...")

        first_event = await manager.ensure_event(
            today,
            "BG TEST - Before rollover"
        )

        print(f"Today's event ID: {first_event.id}")
        print("PASS: Today's event exists.")

        # Step 2: Test idempotency.
        print("\nTesting duplicate prevention...")

        same_event = await manager.ensure_event(
            today,
            "BG TEST - Before rollover"
        )

        if str(same_event.id) != str(first_event.id):
            raise RuntimeError("Duplicate event detected.")

        print("PASS: Existing event reused.")

        input(
            "\nVerify today's test event on Skylight."
            "\nPress Enter to simulate midnight..."
        )

        # Step 3: Simulate the change of date.
        print(f"\nSimulating rollover to {tomorrow}...")

        next_event = await manager.rollover(
            previous_day=today,
            previous_event_id=first_event.id,
            current_day=tomorrow,
            summary="BG TEST - After rollover"
        )

        print(f"Tomorrow's event ID: {next_event.id}")

        # Step 4: Verify today's test event was removed.
        if await manager.find_event(today) is not None:
            raise RuntimeError(
                "Previous day's event still exists."
            )

        print("PASS: Previous day's event deleted.")

        # Step 5: Verify tomorrow's event exists.
        verified = await manager.find_event(tomorrow)

        if (
            verified is None
            or str(verified.id) != str(next_event.id)
        ):
            raise RuntimeError("New day's event not found.")

        print("PASS: New day's event verified.")

        # Step 6: Verify the original event was preserved.
        production_manager = CalendarManager(
            skylight,
            frame_id,
            timezone_name,
            category_ids
        )

        preserved = await production_manager.find_event(
            original_day
        )

        if (
            preserved is None
            or str(preserved.id) != str(original_id)
        ):
            raise RuntimeError(
                "Original glucose event not found."
            )

        print("PASS: Original glucose event preserved.")

        input(
            "\nVerify tomorrow's test event on Skylight."
            "\nPress Enter to clean up the test event..."
        )

        # Step 7: Remove the remaining disposable event.
        await manager.delete_event(
            tomorrow,
            next_event.id
        )

        print("PASS: Test event cleanup complete.")
        print("\nAll rollover checks passed.")


if __name__ == "__main__":
    asyncio.run(main())
