
import json
import math

from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


class ConfigError(ValueError):
    """Raised when application configuration is invalid."""


def require(section, key, parent=""):
    path = f"{parent}.{key}" if parent else key

    if key not in section:
        raise ConfigError(
            f"Missing required configuration property: {path}"
        )

    return section[key]


def require_object(section, key):
    value = require(section, key)

    if not isinstance(value, dict):
        raise ConfigError(
            f"{key} must be a JSON object."
        )

    return value


def require_string(section, key, parent=""):
    value = require(section, key, parent)
    path = f"{parent}.{key}" if parent else key

    if not isinstance(value, str) or not value.strip():
        raise ConfigError(
            f"{path} must be a non-empty string."
        )

    return value


def require_positive_number(section, key, parent=""):
    value = require(section, key, parent)
    path = f"{parent}.{key}" if parent else key

    if (
        isinstance(value, bool)
        or not isinstance(value, (int, float))
        or value <= 0
        or (
            isinstance(value, float)
            and not math.isfinite(value)
        )
    ):
        raise ConfigError(
            f"{path} must be a positive, finite number."
        )

    return value


def validate_config(config):

    if not isinstance(config, dict):
        raise ConfigError(
            "Configuration must be a JSON object."
        )

    # Validate timezone.
    timezone_name = require_string(config, "timezone")

    try:
        tz = ZoneInfo(timezone_name)

    except (ZoneInfoNotFoundError, ValueError) as error:
        raise ConfigError(
            "timezone must be a valid IANA timezone."
        ) from error

    # Validate polling interval.
    require_positive_number(
        config,
        "poll_interval_seconds"
    )

    # Validate Dexcom configuration.
    dexcom = require_object(config, "dexcom")

    require_string(dexcom, "region", "dexcom")

    require_positive_number(
        dexcom,
        "stale_after_minutes",
        "dexcom"
    )

    # Validate Skylight configuration.
    skylight = require_object(config, "skylight")

    require_string(
        skylight,
        "frame_id",
        "skylight"
    )

    require_string(
        skylight,
        "event_title_prefix",
        "skylight"
    )

    category_ids = require(
        skylight,
        "category_ids",
        "skylight"
    )

    if (
        not isinstance(category_ids, list)
        or not category_ids
        or any(
            not isinstance(cid, str)
            or not cid.strip()
            or cid == "REPLACE_WITH_CATEGORY_ID"
            for cid in category_ids
        )
    ):
        raise ConfigError(
            "skylight.category_ids must be a non-empty "
            "list of valid category ID strings."
        )

    if len(category_ids) != len(set(category_ids)):
        raise ConfigError(
            "skylight.category_ids contains duplicates."
        )

    # Validate managed-since date.
    managed_since_value = require_string(
        skylight,
        "managed_since",
        "skylight"
    )

    try:
        managed_since = date.fromisoformat(
            managed_since_value
        )

        if managed_since.isoformat() != managed_since_value:
            raise ValueError("Invalid date format.")

    except ValueError as error:
        raise ConfigError(
            "skylight.managed_since must use YYYY-MM-DD."
        ) from error

    if managed_since > datetime.now(tz).date():
        raise ConfigError(
            "skylight.managed_since cannot be in the future."
        )

    return config


def load_config(path):
    path = Path(path)

    try:
        with path.open(encoding="utf-8") as file:
            config = json.load(file)

    except FileNotFoundError as error:
        raise ConfigError(
            f"Configuration file not found: {path}"
        ) from error

    except json.JSONDecodeError as error:
        raise ConfigError(
            "Invalid JSON in configuration file "
            f"at line {error.lineno}, "
            f"column {error.colno}."
        ) from error

    except UnicodeError as error:
        raise ConfigError(
            "Configuration file must use UTF-8 encoding."
        ) from error

    except OSError as error:
        raise ConfigError(
            f"Unable to read configuration file: {path}"
        ) from error

    return validate_config(config)
