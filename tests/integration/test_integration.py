
import asyncio
from datetime import datetime, timezone
from getpass import getpass
from zoneinfo import ZoneInfo

from pydexcom import Dexcom
from pyskylight import PasswordAuth, Skylight

FRAME_ID = "5483692"
EVENT_ID = "15554225742"
TIMEZONE = "America/Chicago"
STALE_AFTER_MINUTES = 10


async def main():
    # Retrieve credentials
    dexcom_username = input("Dexcom username: ")
    dexcom_password = getpass("Dexcom password: ")

    skylight_email = input("Skylight email: ")
    skylight_password = getpass("Skylight password: ")

    # Retrieve glucose reading
    print("\nRetrieving Dexcom glucose reading...")

    dexcom = Dexcom(
        username=dexcom_username,
        password=dexcom_password,
        region="us"
    )

    reading = dexcom.get_current_glucose_reading()

    if reading is None:
        summary = "BG: Data unavailable"

    elif reading.datetime.utcoffset() is None:
        summary = "BG: Invalid timestamp"

    else:
        local_time = reading.datetime.astimezone(
            ZoneInfo(TIMEZONE)
        )

        age_minutes = (
            datetime.now(timezone.utc)
            - reading.datetime.astimezone(timezone.utc)
        ).total_seconds() / 60

        print(f"Glucose:   {reading.value} mg/dL")
        print(f"Trend:     {reading.trend_description}")
        print(f"Timestamp: {local_time}")
        print(f"Age:       {age_minutes:.1f} minutes")

        if age_minutes < -2:
            summary = "BG: Invalid timestamp"

        elif age_minutes >= STALE_AFTER_MINUTES:
            summary = "BG: STALE - Check Dexcom"

        else:
            summary = (
                f"BG {reading.value} mg/dL "
                f"{reading.trend_arrow} | "
                f"{local_time.strftime('%I:%M %p')}"
            )

    # Update Skylight calendar event
    print(f"\nUpdating Skylight event {EVENT_ID}...")
    print(f"New summary: {summary}")

    async with Skylight(
        PasswordAuth(skylight_email, skylight_password)
    ) as skylight:

        event = await skylight.update_calendar_event(
            FRAME_ID,
            EVENT_ID,
            summary=summary
        )

        print("\nSkylight event updated successfully.")
        print(f"Event ID: {event.id}")
        print(f"Summary:  {event.summary}")
        print(f"All day:  {event.all_day}")


if __name__ == "__main__":
    asyncio.run(main())
