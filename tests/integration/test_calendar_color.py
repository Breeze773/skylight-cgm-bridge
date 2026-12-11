
import asyncio
import json
from datetime import datetime, timedelta, timezone
from getpass import getpass
from pathlib import Path
from uuid import uuid4
from zoneinfo import ZoneInfo

from pyskylight import PasswordAuth, Skylight


async def main():
    config_path = (
        Path(__file__).resolve().parents[2] / "config.json"
    )

    with config_path.open(encoding="utf-8") as file:
        config = json.load(file)

    frame_id = config["skylight"]["frame_id"]
    timezone_name = config["timezone"]

    default_category_ids = [
        str(category_id)
        for category_id in config["skylight"]["category_ids"]
    ]

    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    today = datetime.now(ZoneInfo(timezone_name)).date()
    tomorrow = today + timedelta(days=1)

    starts_at = datetime.combine(
        today, datetime.min.time(), tzinfo=timezone.utc
    ).isoformat()

    ends_at = datetime.combine(
        tomorrow, datetime.min.time(), tzinfo=timezone.utc
    ).isoformat()

    async with Skylight(PasswordAuth(email, password)) as skylight:

        # Discover category IDs dynamically.
        categories = await skylight.get_categories(frame_id)

        required_labels = [
            "Glucose Normal",
            "Glucose High",
            "Glucose Low",
        ]

        category_map = {}

        for label in required_labels:
            matches = [
                category for category in categories
                if category.label == label
            ]

            if len(matches) != 1:
                raise RuntimeError(
                    f"Expected exactly one category named {label}"
                )

            category_map[label] = str(matches[0].id)

        print("\nDiscovered categories:")

        for label, category_id in category_map.items():
            print(f"  {label}: {category_id}")

        event_id = None

        try:
            # Create a temporary event with a unique test marker.
            test_marker = f"cgm-color-test:{uuid4()}"

            event = await skylight.create_calendar_event(
                frame_id,
                summary="TEST ONLY: Glucose Normal",
                description=test_marker,
                starts_at=starts_at,
                ends_at=ends_at,
                all_day=True,
                timezone=timezone_name,
                category_ids=[
                    category_map["Glucose Normal"]
                ],
                kind="standard",
            )

            event_id = str(event.id)

            print(f"\nCreated test event: {event_id}")
            print("Expected color: GREEN")

            input(
                "Verify the color on Skylight, "
                "then press Enter..."
            )

            # Update the existing event through each color.
            test_cases = [
                (
                    "Glucose High",
                    "RED",
                    [category_map["Glucose High"]],
                ),
                (
                    "Glucose Low",
                    "ORANGE",
                    [category_map["Glucose Low"]],
                ),
                (
                    "Glucose Normal",
                    "GREEN",
                    [category_map["Glucose Normal"]],
                ),
                (
                    "Default",
                    "ORIGINAL LABEL COLOR",
                    default_category_ids,
                ),
            ]

            for label, color, category_ids in test_cases:

                print(f"\nChanging event to: {label}")

                updated_event = (
                    await skylight.update_calendar_event(
                        frame_id,
                        event_id,
                        summary=f"TEST ONLY: {label}",
                        category_ids=category_ids,
                    )
                )

                if str(updated_event.id) != event_id:
                    raise RuntimeError(
                        "Unexpected event ID change"
                    )

                print(f"Event ID: {updated_event.id}")
                print(f"Expected color: {color}")
                print("PASS: Event ID unchanged")

                input(
                    "Verify the color on Skylight, "
                    "then press Enter..."
                )

            print("\nAll update requests completed.")

        finally:
            if event_id is not None:
                print(f"\nDeleting test event: {event_id}")

                await skylight.delete_calendar_event(
                    frame_id,
                    event_id,
                )

                print("Temporary test event deleted.")


if __name__ == "__main__":
    asyncio.run(main())
