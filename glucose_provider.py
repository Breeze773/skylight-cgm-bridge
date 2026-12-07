
import math

from dataclasses import dataclass
from datetime import datetime, timezone


@dataclass(frozen=True, repr=False)
class GlucoseDisplay:
    """Formatted glucose display and range classification."""

    summary: str
    classification: str = "fallback"


def classify_glucose(value, color_coding=None):
    """Classify a valid glucose reading using configured thresholds."""

    if not color_coding or not color_coding.get("enabled", False):
        return "fallback"

    low_threshold = color_coding["low_threshold"]
    high_threshold = color_coding["high_threshold"]

    if value <= low_threshold:
        return "low"

    if value > high_threshold:
        return "high"

    return "normal"


def format_glucose_display(
    reading,
    now,
    tz,
    prefix,
    stale_after_minutes,
    color_coding=None
):
    """Format and classify a current glucose reading."""

    if reading is None:
        return GlucoseDisplay(
            summary=f"{prefix}: Data unavailable"
        )

    timestamp = reading.datetime

    if timestamp is None or timestamp.utcoffset() is None:
        return GlucoseDisplay(
            summary=f"{prefix}: Invalid timestamp"
        )

    age_minutes = (
        now.astimezone(timezone.utc)
        - timestamp.astimezone(timezone.utc)
    ).total_seconds() / 60

    if age_minutes < -2:
        return GlucoseDisplay(
            summary=f"{prefix}: Invalid timestamp"
        )

    if age_minutes >= stale_after_minutes:
        return GlucoseDisplay(
            summary=f"{prefix}: STALE - Check Dexcom"
        )

    local_time = timestamp.astimezone(tz)

    # Never display yesterday's reading on today's event.
    if local_time.date() != now.astimezone(tz).date():
        return GlucoseDisplay(
            summary=f"{prefix}: Waiting for today's reading"
        )

    value = reading.value

    # Reject invalid glucose values.
    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value <= 0
        or (
            isinstance(value, float)
            and not math.isfinite(value)
        )
    ):
        return GlucoseDisplay(
            summary=f"{prefix}: Data unavailable"
        )

    formatted_time = local_time.strftime(
        "%I:%M %p"
    ).lstrip("0")

    summary = (
        f"{prefix} {value} mg/dL "
        f"{reading.trend_arrow} | "
        f"{formatted_time}"
    )

    classification = classify_glucose(
        value,
        color_coding
    )

    return GlucoseDisplay(
        summary=summary,
        classification=classification
    )


def format_glucose_summary(
    reading,
    now,
    tz,
    prefix,
    stale_after_minutes
):
    """Preserve the original string-based formatting interface."""

    return format_glucose_display(
        reading=reading,
        now=now,
        tz=tz,
        prefix=prefix,
        stale_after_minutes=stale_after_minutes
    ).summary


def get_glucose_summary(dexcom, config, tz):
    """Preserve the original glucose summary interface."""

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


def get_glucose_display(dexcom, config, tz):
    """Retrieve, format and classify a glucose reading."""

    reading = dexcom.get_current_glucose_reading()

    return format_glucose_display(
        reading=reading,
        now=datetime.now(timezone.utc),
        tz=tz,
        prefix=config["skylight"]["event_title_prefix"],
        stale_after_minutes=config["dexcom"][
            "stale_after_minutes"
        ],
        color_coding=config["skylight"].get(
            "color_coding"
        )
    )
