
from datetime import datetime, timezone


def format_glucose_summary(
    reading,
    now,
    tz,
    prefix,
    stale_after_minutes
):
    if reading is None:
        return f"{prefix}: Data unavailable"

    timestamp = reading.datetime

    if timestamp.utcoffset() is None:
        return f"{prefix}: Invalid timestamp"

    age_minutes = (
        now.astimezone(timezone.utc)
        - timestamp.astimezone(timezone.utc)
    ).total_seconds() / 60

    if age_minutes < -2:
        return f"{prefix}: Invalid timestamp"

    if age_minutes >= stale_after_minutes:
        return f"{prefix}: STALE - Check Dexcom"

    local_time = timestamp.astimezone(tz)

    # Never display yesterday's reading on today's event.
    if local_time.date() != now.astimezone(tz).date():
        return f"{prefix}: Waiting for today's reading"

    formatted_time = local_time.strftime(
        "%I:%M %p"
    ).lstrip("0")

    return (
        f"{prefix} {reading.value} mg/dL "
        f"{reading.trend_arrow} | "
        f"{formatted_time}"
    )


def get_glucose_summary(dexcom, config, tz):
    reading = dexcom.get_current_glucose_reading()

    return format_glucose_summary(
        reading=reading,
        now=datetime.now(timezone.utc),
        tz=tz,
        prefix=config["skylight"]["event_title_prefix"],
        stale_after_minutes=config["dexcom"][
            "stale_after_minutes"
        ]
    )
