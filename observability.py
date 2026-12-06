"""Privacy-preserving service status, logging and polling heartbeat."""
import json
import logging
import os
import tempfile
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

LOGGER = logging.getLogger("skylight_cgm_bridge")


def configure_logging(level=None):
    level = (level or os.getenv("CGM_LOG_LEVEL", "INFO")).strip().upper()
    valid = {"DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"}
    invalid = level not in valid
    if invalid:
        level = "INFO"
    handler = logging.StreamHandler()
    formatter = logging.Formatter(
        "%(asctime)s %(levelname)s %(message)s", "%Y-%m-%dT%H:%M:%SZ"
    )
    formatter.converter = time.gmtime
    handler.setFormatter(formatter)
    LOGGER.handlers.clear()
    LOGGER.addHandler(handler)
    LOGGER.setLevel(level)
    LOGGER.propagate = False  # Do not enable verbose third-party HTTP logging.
    if invalid:
        LOGGER.warning("Invalid CGM_LOG_LEVEL; using INFO")


def log(message, level=logging.INFO):
    LOGGER.log(level, message)


def utc_timestamp():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


@dataclass
class ServiceStatus:
    status: str = "unknown"
    last_success_at: str | None = None
    last_failure_at: str | None = None
    last_error: str | None = None

    def success(self):
        self.status = "ok"
        self.last_success_at = utc_timestamp()
        self.last_error = None

    def failure(self, error):
        self.status = "error"
        self.last_failure_at = utc_timestamp()
        self.last_error = type(error).__name__  # Never record exception text.

    def snapshot(self):
        return {
            "status": self.status,
            "last_success_at": self.last_success_at,
            "last_failure_at": self.last_failure_at,
            "last_error": self.last_error,
        }


def health_path():
    return Path(os.environ.get(
        "CGM_HEALTH_FILE",
        str(Path(tempfile.gettempdir()) / "skylight-cgm-bridge-health.json"),
    ))


class HealthMonitor:
    def __init__(self, path=None):
        self.path = Path(path) if path is not None else health_path()
        self._write_failed = False

    def publish(self, state, dexcom=None, skylight=None):
        """Write only at lifecycle transitions and completed polling cycles."""
        services = {
            "dexcom": (dexcom or ServiceStatus()).snapshot(),
            "skylight": (skylight or ServiceStatus()).snapshot(),
        }
        payload = {
            "state": state,
            "heartbeat_epoch": time.time(),
            "heartbeat_at": utc_timestamp(),
            "services": services,
        }
        temporary = None
        try:
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=self.path.parent,
                prefix=".cgm-health-", delete=False
            ) as file:
                temporary = Path(file.name)
                json.dump(payload, file, indent=2)
            os.replace(temporary, self.path)
        except OSError:
            if not self._write_failed:
                log("Unable to write health status file", logging.WARNING)
            self._write_failed = True
            return False
        else:
            if self._write_failed:
                log("Health status file writing recovered")
            self._write_failed = False
            return True
        finally:
            if temporary is not None:
                try:
                    temporary.unlink(missing_ok=True)
                except OSError:
                    pass
