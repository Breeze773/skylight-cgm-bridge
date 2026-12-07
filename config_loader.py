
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



def validate_color_coding(skylight, default_category_ids):
    """Validate optional glucose color-coding configuration."""

    parent = "skylight.color_coding"

    # Preserve backward compatibility.
    if "color_coding" not in skylight:
        return

    color_coding = skylight["color_coding"]

    if not isinstance(color_coding, dict):
        raise ConfigError(
            f"{parent} must be a JSON object."
        )

    enabled = require(
        color_coding,
        "enabled",
        parent
    )

    if not isinstance(enabled, bool):
        raise ConfigError(
            f"{parent}.enabled must be a boolean."
        )

    # Disabled color coding requires no additional settings.
    # Disabled color coding does not require thresholds.
    # Retained category mappings still support event recovery.
    if not enabled and "category_ids" not in color_coding:
        return

    if enabled:
        low_threshold = require_positive_number(
            color_coding,
            "low_threshold",
            parent
        )

        high_threshold = require_positive_number(
            color_coding,
            "high_threshold",
            parent
        )

        if low_threshold >= high_threshold:
            raise ConfigError(
                f"{parent}.low_threshold must be less than "
                "high_threshold."
            )
    category_ids = require(
        color_coding,
        "category_ids",
        parent
    )

    if not isinstance(category_ids, dict):
        raise ConfigError(
            f"{parent}.category_ids must be a JSON object."
        )

    configured_ids = []

    placeholders = {
        "REPLACE_WITH_CATEGORY_ID",
        "LOW_CATEGORY_ID",
        "NORMAL_CATEGORY_ID",
        "HIGH_CATEGORY_ID",
    }

    for range_name in ("low", "normal", "high"):

        category_id = require_string(
            category_ids,
            range_name,
            f"{parent}.category_ids"
        )

        if (
            category_id in placeholders
            or category_id != category_id.strip()
        ):
            raise ConfigError(
                f"{parent}.category_ids.{range_name} "
                "must contain a valid category ID."
            )

        configured_ids.append(category_id)

    if len(configured_ids) != len(set(configured_ids)):
        raise ConfigError(
            f"{parent}.category_ids must contain "
            "three distinct category IDs."
        )

    fallback_ids = {
        cid.strip() for cid in default_category_ids
    }

    if set(configured_ids).intersection(fallback_ids):
        raise ConfigError(
            f"{parent}.category_ids must not overlap "
            "with skylight.category_ids."
        )


def validate_recovery_category_sets(skylight):
    """Validate explicitly permitted historical category assignments."""

    assignments = skylight.get(
        "recovery_category_sets", []
    )

    if not isinstance(assignments, list):
        raise ConfigError(
            "skylight.recovery_category_sets must be a list."
        )

    for assignment in assignments:
        if (
            not isinstance(assignment, list)
            or not assignment
            or any(
                not isinstance(cid, str)
                or not cid.strip()
                or cid != cid.strip()
                or cid in {
                    "REPLACE_WITH_CATEGORY_ID",
                    "LOW_CATEGORY_ID",
                    "NORMAL_CATEGORY_ID",
                    "HIGH_CATEGORY_ID",
                }
                for cid in assignment
            )
        ):
            raise ConfigError(
                "Each recovery category assignment must "
                "be a non-empty list of valid category IDs."
            )

        if len(assignment) != len(set(assignment)):
            raise ConfigError(
                "Recovery category assignment contains duplicates."
            )


def get_recognized_category_sets(skylight):
    """Return category assignments for a validated configuration."""

    assignments = [
        list(skylight["category_ids"])
    ]

    color_coding = skylight.get("color_coding", {})

    # Recognize configured color categories even when
    # color coding is disabled.
    color_categories = color_coding.get(
        "category_ids", {}
    )

    for range_name in ("low", "normal", "high"):
        if range_name in color_categories:
            assignments.append(
                [color_categories[range_name]]
            )

    # Include explicitly permitted historical assignments.
    for assignment in skylight.get(
        "recovery_category_sets", []
    ):
        assignments.append(list(assignment))

    return assignments


def get_recognized_category_sets(skylight):
    """Return category assignments for a validated configuration."""

    assignments = [
        list(skylight["category_ids"])
    ]

    color_coding = skylight.get("color_coding", {})

    # Recognize configured color categories even when
    # color coding is disabled.
    color_categories = color_coding.get(
        "category_ids", {}
    )

    for range_name in ("low", "normal", "high"):
        if range_name in color_categories:
            assignments.append(
                [color_categories[range_name]]
            )

    # Include explicitly permitted historical assignments.
    for assignment in skylight.get(
        "recovery_category_sets", []
    ):
        assignments.append(list(assignment))

    return assignments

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
    # Validate optional glucose color coding.
    validate_color_coding(skylight, category_ids)

    validate_recovery_category_sets(skylight)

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
