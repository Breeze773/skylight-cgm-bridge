
import asyncio
import json
from datetime import date, timedelta
from getpass import getpass
from pathlib import Path

from pyskylight import PasswordAuth, Skylight

CONFIG_PATH = Path(__file__).resolve().parents[2] / "config.json"

OWNERSHIP_MARKER = "managed-by: skylight-cgm-bridge"


def get_category_ids(event):
    if event.category_ids:
        return [str(cid) for cid in event.category_ids]

    if event.category_id:
        return [str(event.category_id)]

    return []


def is_managed_event(event):
    return (
        event.all_day is True
        and event.description == OWNERSHIP_MARKER
    )


async def main():
    with CONFIG_PATH.open(encoding="utf-8") as file:
        config = json.load(file)

    frame_id = config["skylight"]["frame_id"]
    original_event_id = config["skylight"]["event_id"]
    timezone = config["timezone"]

    target_date = date.fromisoformat(
        config["skylight"]["event_date"]
    )
    next_date = target_date + timedelta(days=1)

    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    async with Skylight(
        PasswordAuth(email, password)
    ) as skylight:

        async def get_events():
            return await skylight.get_calendar_events(
                frame_id,
                date_min=target_date.isoformat(),
                date_max=next_date.isoformat(),
                timezone=timezone,
                include=["categories"]
            )

        print("\nRetrieving calendar events...")
        events = await get_events()

        managed_events = [
            event for event in events
            if is_managed_event(event)
        ]

        if len(managed_events) > 1:
            raise RuntimeError(
                "Multiple managed events found. "
                "No changes made."
            )

        if managed_events:
            existing = managed_events[0]

            if str(existing.id) != str(original_event_id):
                raise RuntimeError(
                    "Managed event does not match "
                    "the configured event ID."
                )

            print("Existing managed event found.")
            print(f"Event ID: {existing.id}")
            print("Adoption not required.")

        else:
            original = next(
                (
                    event for event in events
                    if str(event.id) == str(original_event_id)
                ),
                None
            )

            if original is None:
                raise RuntimeError(
                    "Original glucose event not found."
                )

            if not original.all_day:
                raise RuntimeError(
                    "Original event is not all-day."
                )

            if not get_category_ids(original):
                raise RuntimeError(
                    "Original event has no category."
                )

            if original.description:
                raise RuntimeError(
                    "Original event already has a "
                    "description. No changes made."
                )

            print("\nOriginal glucose event found.")
            print(f"Event ID: {original.id}")
            print(f"Summary:  {original.summary}")

            confirmation = input(
                "\nAdopt this event? (yes/no): "
            )

            if confirmation.lower().strip() != "yes":
                print("Adoption cancelled.")
                return

            await skylight.update_calendar_event(
                frame_id,
                original_event_id,
                description=OWNERSHIP_MARKER
            )

            print("Ownership marker assigned.")

        # Rediscover the event without searching by ID
        print("\nDiscovering managed calendar events...")

        events = await get_events()

        managed_events = [
            event for event in events
            if is_managed_event(event)
        ]

        if len(managed_events) != 1:
            raise RuntimeError(
                "Expected exactly one managed event."
            )

        managed = managed_events[0]

        if str(managed.id) != str(original_event_id):
            raise RuntimeError(
                "Discovered unexpected event ID."
            )

        print("\nPASS: Exactly one managed event found.")
        print(f"Event ID:     {managed.id}")
        print(f"Summary:      {managed.summary}")
        print(f"Description:  {managed.description}")
        print(f"All day:      {managed.all_day}")
        print(f"Starts at:    {managed.starts_at}")
        print(f"Ends at:      {managed.ends_at}")
        print(f"Category IDs: {get_category_ids(managed)}")

        print("\nPASS: Ownership discovery successful.")


if __name__ == "__main__":
    asyncio.run(main())
