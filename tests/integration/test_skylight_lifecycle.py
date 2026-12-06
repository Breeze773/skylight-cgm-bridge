
import asyncio
import json
from datetime import datetime, timedelta
from getpass import getpass
from pathlib import Path
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.json"

TEST_TITLE = "BG TEST - Lifecycle"
TEST_MARKER = "managed-by: skylight-cgm-bridge-test"


async def main():
    with CONFIG_PATH.open(encoding="utf-8") as file:
        config = json.load(file)

    frame_id = config["skylight"]["frame_id"]
    original_event_id = config["skylight"]["event_id"]
    timezone = config["timezone"]
    tz = ZoneInfo(timezone)

    today = datetime.now(tz).date()
    tomorrow = today + timedelta(days=1)

    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    async with Skylight(
        PasswordAuth(email, password)
    ) as skylight:

        async def get_events():
            return await skylight.get_calendar_events(
                frame_id,
                date_min=today.isoformat(),
                date_max=tomorrow.isoformat(),
                timezone=timezone,
                include=["categories"]
            )

        # Retrieve the original glucose event
        print("\nRetrieving original glucose event...")

        events = await get_events()

        original = next(
            (
                event for event in events
                if str(event.id) == str(original_event_id)
            ),
            None
        )

        if original is None:
            print("ERROR: Original glucose event not found.")
            return

        category_ids = original.category_ids

        if not category_ids and original.category_id:
            category_ids = [original.category_id]

        print(f"Original event ID: {original.id}")
        print(f"All day:           {original.all_day}")
        print(f"Starts at:         {original.starts_at}")
        print(f"Ends at:           {original.ends_at}")
        print(f"Category IDs:      {category_ids}")

        if not original.all_day:
            print("ERROR: Original event is not all-day.")
            return

        if not category_ids:
            print("ERROR: No category IDs found.")
            return

        if not original.starts_at or not original.ends_at:
            print("ERROR: Original dates not found.")
            return

        # Discover the category names and colors
        print("\nRetrieving categories...")

        categories = await skylight.get_categories(frame_id)

        for category in categories:
            if str(category.id) in map(str, category_ids):
                print(f"Category ID: {category.id}")
                print(f"Label:       {category.label}")
                print(f"Color:       {category.color}")

        # Prevent accidental duplicate test events
        if any(
            event.description == TEST_MARKER
            for event in events
        ):
            print("ERROR: Previous lifecycle test event exists.")
            print("Remove the previous test event before retrying.")
            return

        # Create a disposable calendar event
        print("\nCreating test event...")

        created = await skylight.create_calendar_event(
            frame_id,
            summary=TEST_TITLE,
            description=TEST_MARKER,
            starts_at=original.starts_at.isoformat(),
            ends_at=original.ends_at.isoformat(),
            all_day=True,
            timezone=timezone,
            category_ids=category_ids,
            kind="standard"
        )

        test_event_id = str(created.id)

        print(f"Created event ID: {test_event_id}")
        print(f"Summary:          {created.summary}")
        print(f"Description:      {created.description}")
        print(f"All day:          {created.all_day}")
        print(f"Starts at:        {created.starts_at}")
        print(f"Ends at:          {created.ends_at}")

        # Retrieve the event again to verify persistence
        events = await get_events()

        test_event = next(
            (
                event for event in events
                if str(event.id) == test_event_id
            ),
            None
        )

        if test_event is None:
            print("ERROR: Created event could not be found.")
            return

        # Safety checks before deletion
        if (
            not test_event_id
            or test_event_id == str(original_event_id)
            or test_event.description != TEST_MARKER
            or not test_event.all_day
        ):
            print("ERROR: Event ownership validation failed.")
            print("No events will be deleted.")
            return

        print("\nEvent creation and ownership verified.")

        input(
            "\nVerify the test event on your Skylight."
            "\nPress Enter to continue with deletion..."
        )

        # Delete ONLY the newly created test event
        print(f"\nDeleting test event {test_event_id}...")

        await skylight.delete_calendar_event(
            frame_id,
            test_event_id
        )

        # Verify deletion
        events = await get_events()
        remaining_ids = {str(event.id) for event in events}

        if test_event_id in remaining_ids:
            print("FAIL: Test event still exists.")
        else:
            print("PASS: Test event successfully deleted.")

        if str(original_event_id) in remaining_ids:
            print("PASS: Original glucose event preserved.")
        else:
            print("FAIL: Original glucose event not found.")


if __name__ == "__main__":
    asyncio.run(main())
