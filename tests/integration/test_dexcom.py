
from getpass import getpass
from pydexcom import Dexcom

username = input("Dexcom username: ")
password = getpass("Dexcom password: ")

dexcom = Dexcom(
    username=username,
    password=password,
    region="us"
)

reading = dexcom.get_current_glucose_reading()

if reading is None:
    print("No recent glucose reading available.")
else:
    print(f"Glucose:   {reading.value} mg/dL")
    print(f"Trend:     {reading.trend_description}")
    print(f"Arrow:     {reading.trend_arrow}")
    print(f"Timestamp: {reading.datetime}")

    print()
    print("Proposed Skylight event title:")
    print(
        f"🩸 {reading.value} mg/dL "
        f"{reading.trend_arrow} | "
        f"{reading.datetime.strftime('%I:%M %p')}"
    )
