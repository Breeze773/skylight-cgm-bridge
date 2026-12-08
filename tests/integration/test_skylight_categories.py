import asyncio
import json
from getpass import getpass
from pathlib import Path

from pyskylight import PasswordAuth, Skylight


async def main():
    config_path = Path(__file__).resolve().parents[2] / "config.json"

    with config_path.open(encoding="utf-8") as file:
        config = json.load(file)

    frame_id = config["skylight"]["frame_id"]

    email = input("Skylight email: ")
    password = getpass("Skylight password: ")

    async with Skylight(PasswordAuth(email, password)) as skylight:
        categories = await skylight.get_categories(frame_id)

        print(f"\nFound {len(categories)} categories.\n")

        for category in categories:
            print(f"ID:    {category.id}")
            print(f"Label: {category.label}")
            print(f"Color: {category.color}")
            print("-" * 40)


if __name__ == "__main__":
    asyncio.run(main())