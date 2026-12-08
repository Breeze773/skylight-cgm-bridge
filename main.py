import asyncio
import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from api_clients import DexcomClient, SkylightClient, RetryPolicy
from calendar_manager import CalendarManager
from config_loader import (
    ConfigError,
    load_config,
    get_recognized_category_sets,
)
from credentials import CredentialError, load_credentials
from glucose_provider import (
    GlucoseDisplay,
    get_glucose_display,
)
from observability import HealthMonitor, configure_logging, log
from shutdown import shutdown_signals, wait_for_shutdown

CONFIG_PATH = Path(__file__).parent / "config.json"


@dataclass
class BridgeState:
    day: date | None = None
    event_id: str | None = None
    last_summary: str | None = None
    cleaned_day: date | None = None
    last_category_ids: tuple[str, ...] | None = None

def select_category_ids(classification, skylight_config):
    """Resolve a glucose classification to a category assignment."""

    fallback_ids = list(
        skylight_config["category_ids"]
    )

    color_coding = skylight_config.get("color_coding", {})

    if not color_coding.get("enabled", False):
        return fallback_ids

    if classification not in ("low", "normal", "high"):
        return fallback_ids

    return [
        color_coding["category_ids"][classification]
    ]


async def retrieve_glucose_display(dexcom, config, tz):
    """Retrieve glucose with a neutral fallback on failure."""

    try:
        return await asyncio.to_thread(
            get_glucose_display,
            dexcom,
            config,
            tz
        )

    except Exception as error:
        log(
            "Dexcom retrieval failed: "
            f"{type(error).__name__}",
            logging.WARNING
        )

        prefix = config["skylight"]["event_title_prefix"]

        return GlucoseDisplay(
            summary=f"{prefix}: Data unavailable"
        )


async def update_calendar_display(
    skylight,
    frame_id,
    state,
    display,
    skylight_config
):
    """Update the summary and category only when needed."""

    category_ids = select_category_ids(
        display.classification,
        skylight_config
    )

    category_key = tuple(sorted(category_ids))

    if (
        display.summary == state.last_summary
        and category_key == state.last_category_ids
    ):
        log("No change - skipping update", logging.DEBUG)
        return False

    try:
        await skylight.update_calendar_event(
            frame_id,
            state.event_id,
            summary=display.summary,
            category_ids=category_ids
        )

    except Exception:
        # Force rediscovery following an uncertain update.
        state.event_id = None
        state.last_summary = None
        state.last_category_ids = None
        raise

    # Cache state only after a successful update.
    state.last_summary = display.summary
    state.last_category_ids = category_key

    log("Skylight event updated")

    return True

def seconds_until_next_poll(tz, poll_interval, now=None):
    if now is None:
        now = datetime.now(tz)

    local_now = now.astimezone(tz)
    next_midnight = datetime.combine(
        local_now.date() + timedelta(days=1),
        time.min,
        tzinfo=tz
    )
    # Calculate using UTC to correctly handle DST.
    seconds_until_midnight = (
        next_midnight.astimezone(timezone.utc)
        - now.astimezone(timezone.utc)
    ).total_seconds()
    return max(0, min(poll_interval, seconds_until_midnight))


async def prepare_calendar_day(
    manager, state, current_day, managed_since, prefix
):
    # Discover or create today's event.
    if state.day != current_day or state.event_id is None:
        log(f"Preparing calendar event for {current_day}")
        event = await manager.ensure_event(
            current_day, f"{prefix}: Waiting for reading"
        )
        state.day = current_day
        state.event_id = str(event.id)
        state.last_summary = None
        state.last_category_ids = None
        log(f"Calendar event ready: {state.event_id}")

    # Failed cleanup is retried on the next poll.
    if state.cleaned_day != current_day:
        try:
            deleted = await manager.cleanup_expired_events(
                current_day=current_day,
                managed_since=managed_since
            )
        except Exception as error:
            log(
                "Historical cleanup failed: "
                f"{type(error).__name__}",
                logging.WARNING
            )
        else:
            state.cleaned_day = current_day
            log(
                "Historical cleanup complete. "
                f"Deleted {len(deleted)} event(s)."
            )


async def main():
    config = load_config(CONFIG_PATH)
    try:
        retry_policy = RetryPolicy.from_config(config.get("retry", {}))
    except ValueError as error:
        raise ConfigError(str(error)) from error

    timezone_name = config["timezone"]
    tz = ZoneInfo(timezone_name)
    poll_interval = config["poll_interval_seconds"]
    frame_id = config["skylight"]["frame_id"]
    category_ids = config["skylight"]["category_ids"]
    prefix = config["skylight"]["event_title_prefix"]
    managed_since = date.fromisoformat(config["skylight"]["managed_since"])

    credentials = load_credentials()
    log("Credentials loaded successfully")
    log("Starting Skylight CGM Bridge")

    dexcom = DexcomClient(
        credentials=credentials,
        region=config["dexcom"]["region"],
        retry_policy=retry_policy
    )
    state = BridgeState()
    stop_event = asyncio.Event()
    health = HealthMonitor()
    health.publish("starting")

    async with shutdown_signals(stop_event), SkylightClient(
        credentials, retry_policy=retry_policy
    ) as skylight:
        manager = CalendarManager(
            skylight=skylight,
            frame_id=frame_id,
            timezone_name=timezone_name,
            category_ids=category_ids,
            recognized_category_sets=(
                get_recognized_category_sets(
                    config["skylight"]
                )
            )
        )

        try:
            while not stop_event.is_set():
                current_day = datetime.now(tz).date()
                try:
                    # Handle startup, recovery and rollover.
                    await prepare_calendar_day(
                        manager, state, current_day, managed_since, prefix
                    )
                    if stop_event.is_set():
                        break
                    if datetime.now(tz).date() != current_day:
                        continue


                    # Retrieve, format and classify glucose.
                    display = await retrieve_glucose_display(
                        dexcom, config, tz
                    )

                    if stop_event.is_set():
                        break

                    if datetime.now(tz).date() != current_day:
                        continue

                    # Update the summary and category together.
                    await update_calendar_display(
                        skylight=skylight,
                        frame_id=frame_id,
                        state=state,
                        display=display,
                        skylight_config=config["skylight"]
                    )


                except Exception as error:
                    log(
                        "Polling cycle failed: "
                        f"{type(error).__name__}",
                        logging.WARNING
                    )

                health.publish("running", dexcom.health, skylight.health)

                if datetime.now(tz).date() != current_day:
                    continue
                await wait_for_shutdown(
                    stop_event, seconds_until_next_poll(tz, poll_interval)
                )
        finally:
            log("Shutdown initiated")
            health.publish("stopping", dexcom.health, skylight.health)
            # Best-effort graceful shutdown warning.
            try:
                today = datetime.now(tz).date()
                if state.event_id and state.day == today:
                    event = await manager.find_event(today)
                    if event is not None and str(event.id) == state.event_id:
                        await skylight.update_calendar_event(
                            frame_id,
                            state.event_id,
                            summary=f"{prefix}: Bridge stopped",
                            category_ids=category_ids
                        )
                        log("Shutdown status displayed")
            except Exception:
                log("Unable to display shutdown status", logging.WARNING)

    # Publish final status only after exiting the API context.
    health.publish("stopped", dexcom.health, skylight.health)
    log("Skylight CGM Bridge stopped")


if __name__ == "__main__":
    configure_logging()
    try:
        asyncio.run(main())
    except ConfigError as error:
        log(f"CONFIGURATION ERROR: {error}", logging.ERROR)
        raise SystemExit(2)
    except CredentialError as error:
        log(f"CREDENTIAL ERROR: {error}", logging.ERROR)
        raise SystemExit(3)
    except KeyboardInterrupt:
        log("Skylight CGM Bridge stopped")
