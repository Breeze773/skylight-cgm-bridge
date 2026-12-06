"""Local liveness check. No API calls, credentials or glucose information."""
import argparse
import json
import math
import os
import time
from pathlib import Path

from observability import health_path


def check_health(path, max_age=300, now=None):
    if now is None:
        now = time.time()
    if not math.isfinite(max_age) or max_age <= 0:
        return False, "Invalid heartbeat age limit"
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("Invalid health document")
        heartbeat = data["heartbeat_epoch"]
        if (isinstance(heartbeat, bool) or not isinstance(heartbeat, (int, float))
                or not math.isfinite(heartbeat)):
            raise ValueError("Invalid heartbeat")
    except (OSError, UnicodeError, ValueError, KeyError, OverflowError):
        return False, "Health status missing or invalid"
    if data.get("state") != "running":
        return False, "Bridge is not running"
    age = now - heartbeat
    if age < -5 or age > max_age:
        return False, "Polling heartbeat is stale or invalid"
    return True, f"Polling heartbeat healthy ({max(0, age):.0f}s old)"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--max-age", type=float,
                        default=os.getenv("CGM_HEALTH_MAX_AGE_SECONDS", "300"))
    parser.add_argument("--path", type=Path, default=health_path())
    args = parser.parse_args()
    healthy, message = check_health(args.path, args.max_age)
    print(message)
    return 0 if healthy else 1


if __name__ == "__main__":
    raise SystemExit(main())
