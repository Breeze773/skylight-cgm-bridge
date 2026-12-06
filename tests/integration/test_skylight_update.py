
import asyncio
from getpass import getpass

from pyskylight import PasswordAuth, Skylight

FRAME_ID = "5483692"
EVENT_ID = "15554225742"
NEW_SUMMARY = "BG TEST - API Update"


async def main():
    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    async with Skylight(
        PasswordAuth(email, password)
    ) as skylight:

        print(f"\nUpdating event {EVENT_ID}...")

        event = await skylight.update_calendar_event(
            FRAME_ID,
            EVENT_ID,
            summary=NEW_SUMMARY
        )

        print("\nEvent updated successfully.")
        print(f"Event ID: {event.id}")
        print(f"Summary:  {event.summary}")
        print(f"All day:  {event.all_day}")


if __name__ == "__main__":
    asyncio.run(main())
