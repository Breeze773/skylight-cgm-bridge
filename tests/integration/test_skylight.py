
import asyncio
from datetime import datetime, timedelta
from getpass import getpass
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight

FRAME_ID = "5483692"
TIMEZONE = "America/Chicago"


async def main():
    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    today = datetime.now(ZoneInfo(TIMEZONE)).date()
    tomorrow = today + timedelta(days=1)

    async with Skylight(
        PasswordAuth(email, password)
    ) as skylight:

        events = await skylight.get_calendar_events(
            FRAME_ID,
            date_min=today.isoformat(),
            date_max=tomorrow.isoformat(),
            timezone=TIMEZONE
        )

        print(f"\nFound {len(events)} calendar events.\n")

        for event in events:
            print(f"Event ID: {event.id}")
            print(f"Summary:  {event.summary}")
            print(f"All day:  {event.all_day}")
            print("-" * 40)


if __name__ == "__main__":
    asyncio.run(main())
