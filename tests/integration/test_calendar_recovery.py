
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

TEST_MARKER = (
    "managed-by: skylight-cgm-bridge-recovery-test"
)


async def main():
    with CONFIG_PATH.open(encoding="utf-8") as file:
        config = json.load(file)

    timezone_name = config["timezone"]
    tz = ZoneInfo(timezone_name)

    today = datetime.now(tz).date()

    expired_day_1 = today - timedelta(days=4)
    expired_day_2 = today - timedelta(days=2)

    managed_since = expired_day_1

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

        # Retrieve our production event as a template.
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
            raise RuntimeError(
                "Original glucose event not found."
            )

        if original.description != OWNERSHIP_MARKER:
            raise RuntimeError(
                "Original event ownership mismatch."
            )

        category_ids = get_category_ids(original)

        manager = CalendarManager(
            skylight,
            frame_id,
            timezone_name,
            category_ids,
            marker=TEST_MARKER
        )

        # Create historical test events.
        print("\nCreating historical test events...")

        expired_1 = await manager.ensure_event(
            expired_day_1,
            "BG TEST - Expired 1"
        )

        expired_2 = await manager.ensure_event(
            expired_day_2,
            "BG TEST - Expired 2"
        )

        current = await manager.ensure_event(
            today,
            "BG TEST - Current"
        )

        print(
            f"Expired event 1: {expired_day_1} "
            f"({expired_1.id})"
        )
        print(
            f"Expired event 2: {expired_day_2} "
            f"({expired_2.id})"
        )
        print(
            f"Current event:   {today} "
            f"({current.id})"
        )

        expected_ids = {
            str(expired_1.id),
            str(expired_2.id)
        }

        print("PASS: Test events created.")

        # Create a new manager to simulate a restart.
        manager = CalendarManager(
            skylight,
            frame_id,
            timezone_name,
            category_ids,
            marker=TEST_MARKER
        )

        # Discover historical events without deleting.
        print("\nTesting dry-run cleanup...")

        candidates = await manager.cleanup_expired_events(
            current_day=today,
            managed_since=managed_since,
            dry_run=True
        )

        print(f"Deletion candidates: {candidates}")

        if set(candidates) != expected_ids:
            raise RuntimeError(
                "Unexpected deletion candidates."
            )

        print("PASS: Correct expired events identified.")

        if await manager.find_event(expired_day_1) is None:
            raise RuntimeError("Dry run deleted an event.")

        if await manager.find_event(expired_day_2) is None:
            raise RuntimeError("Dry run deleted an event.")

        print("PASS: Dry run made no changes.")

        input(
            "\nInspect the historical test events on Skylight."
            "\nPress Enter to perform cleanup..."
        )

        # Perform actual cleanup.
        print("\nDeleting expired managed events...")

        deleted = await manager.cleanup_expired_events(
            current_day=today,
            managed_since=managed_since
        )

        print(f"Deleted event IDs: {deleted}")

        if set(deleted) != expected_ids:
            raise RuntimeError(
                "Unexpected deletion results."
            )

        print("PASS: Both expired events deleted.")

        if await manager.find_event(expired_day_1) is not None:
            raise RuntimeError("Expired event 1 remains.")

        if await manager.find_event(expired_day_2) is not None:
            raise RuntimeError("Expired event 2 remains.")

        print("PASS: Historical event removal verified.")

        # Verify today's test event is preserved.
        recovered = await manager.ensure_event(
            today,
            "BG TEST - Current"
        )

        if str(recovered.id) != str(current.id):
            raise RuntimeError(
                "Current event was not preserved."
            )

        print("PASS: Current event preserved and reused.")

        # Verify production event is preserved.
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
                "Production event not preserved."
            )

        print("PASS: Production event preserved.")

        # Repeat cleanup to test idempotency.
        print("\nRepeating historical cleanup...")

        deleted_again = await manager.cleanup_expired_events(
            current_day=today,
            managed_since=managed_since
        )

        if deleted_again:
            raise RuntimeError(
                "Repeated cleanup deleted unexpected events."
            )

        print("PASS: Repeated cleanup made no changes.")

        input(
            "\nVerify only today's test event remains."
            "\nPress Enter to remove the remaining test event..."
        )

        await manager.delete_event(
            today,
            current.id
        )

        print("PASS: Remaining test event removed.")

        print("\nAll recovery checks passed.")


if __name__ == "__main__":
    asyncio.run(main())
