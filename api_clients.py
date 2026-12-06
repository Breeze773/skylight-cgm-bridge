import asyncio
import math
from dataclasses import dataclass
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from time import monotonic

from pydexcom import Dexcom
from pydexcom.errors import AccountError, SessionError
from pyskylight import (
    AuthenticationError, NotAuthorizedError, PasswordAuth, Skylight
)

from observability import ServiceStatus

AUTH_COOLDOWN_SECONDS = 300


class ReconnectCooldownError(RuntimeError):
    """An API operation is temporarily paused."""


@dataclass(frozen=True)
class RetryPolicy:
    initial_seconds: float = 60
    maximum_seconds: float = 900
    auth_seconds: float = 300
    rate_limit_seconds: float = 300
    skylight_timeout_seconds: float = 30

    def __post_init__(self):
        for name in self.__dataclass_fields__:
            value = getattr(self, name)
            if (isinstance(value, bool) or not isinstance(value, (int, float))
                    or not math.isfinite(value) or value <= 0):
                raise ValueError(f"retry.{name} must be a positive finite number")
        if self.maximum_seconds < self.initial_seconds:
            raise ValueError("retry.maximum_seconds must be >= initial_seconds")
        if self.auth_seconds < AUTH_COOLDOWN_SECONDS:
            raise ValueError("retry.auth_seconds must be at least 300")
        if self.rate_limit_seconds < 300:
            raise ValueError("retry.rate_limit_seconds must be at least 300")

    @classmethod
    def from_config(cls, config):
        if not isinstance(config, dict):
            raise ValueError("retry must be a JSON object")
        if set(config) - set(cls.__dataclass_fields__):
            raise ValueError("retry contains an unknown property")
        return cls(**config)


class Backoff:
    def __init__(self, policy):
        self.policy = policy
        self.retry_at = 0.0
        self.delay = 0.0
        self.failures = 0

    def check(self, service):
        remaining = self.retry_at - monotonic()
        if remaining > 0:
            raise ReconnectCooldownError(
                f"{service} cooldown: {math.ceil(remaining)}s remaining"
            )

    def fail(self, minimum=0):
        self.failures += 1
        self.delay = (self.policy.initial_seconds if self.delay == 0
                      else min(self.policy.maximum_seconds, self.delay * 2))
        self.retry_at = monotonic() + max(self.delay, minimum)

    def reset(self):
        self.retry_at = 0.0
        self.delay = 0.0
        self.failures = 0


def rate_limit_delay(error, policy):
    """Return a cooldown for recognizable HTTP 429 errors; otherwise zero."""
    seen = set()
    while error is not None and id(error) not in seen:
        seen.add(id(error))
        response = getattr(error, "response", None)
        statuses = [getattr(error, "status", None),
                    getattr(error, "status_code", None),
                    getattr(response, "status_code", None),
                    getattr(response, "status", None)]
        if 429 in statuses or type(error).__name__ == "RateLimitError":
            delay = policy.rate_limit_seconds
            for obj in (error, response):
                headers = getattr(obj, "headers", None)
                if headers is None:
                    continue
                try:
                    value = next((v for k, v in headers.items()
                                  if str(k).lower() == "retry-after"), None)
                    if value is None:
                        continue
                    try:
                        seconds = float(value)
                    except (TypeError, ValueError):
                        seconds = (parsedate_to_datetime(value).astimezone(timezone.utc)
                                   - datetime.now(timezone.utc)).total_seconds()
                    if math.isfinite(seconds):
                        delay = max(delay, seconds)
                except (AttributeError, TypeError, ValueError, OverflowError):
                    continue
            return delay
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    return 0


class DexcomClient:
    def __init__(self, credentials, region, retry_policy=None):
        self._credentials = credentials
        self._region = region
        self._client = None
        self._policy = retry_policy or RetryPolicy()
        self._backoff = Backoff(self._policy)
        self.health = ServiceStatus()

    def get_current_glucose_reading(self):
        self._backoff.check("Dexcom")
        try:
            if self._client is None:
                self._client = Dexcom(
                    username=self._credentials.dexcom_username,
                    password=self._credentials.dexcom_password,
                    region=self._region,
                )
            reading = self._client.get_current_glucose_reading()
        except Exception as error:
            self.health.failure(error)
            minimum = rate_limit_delay(error, self._policy)
            if isinstance(error, (AccountError, SessionError)):
                self._client = None
                minimum = max(minimum, self._policy.auth_seconds)
            self._backoff.fail(minimum)
            raise
        self._backoff.reset()
        self.health.success()
        return reading


class SkylightClient:
    def __init__(self, credentials, retry_policy=None):
        self._credentials = credentials
        self._client = None
        self._policy = retry_policy or RetryPolicy()
        self._backoff = Backoff(self._policy)
        self.health = ServiceStatus()

    async def __aenter__(self):
        return self

    async def __aexit__(self, exc_type, exc, traceback):
        await self.close()

    async def close(self):
        client, self._client = self._client, None
        if client is not None:
            await client.close()

    async def _call(self, method, *args, **kwargs):
        self._backoff.check("Skylight")
        try:
            if self._client is None:
                self._client = Skylight(PasswordAuth(
                    self._credentials.skylight_email,
                    self._credentials.skylight_password,
                ))
            result = await asyncio.wait_for(
                getattr(self._client, method)(*args, **kwargs),
                timeout=self._policy.skylight_timeout_seconds,
            )
        except Exception as error:
            self.health.failure(error)
            minimum = rate_limit_delay(error, self._policy)
            auth_failed = isinstance(error, (AuthenticationError, NotAuthorizedError))
            if auth_failed:
                minimum = max(minimum, self._policy.auth_seconds)
            self._backoff.fail(minimum)
            if auth_failed or isinstance(error, TimeoutError):
                try:
                    await self.close()
                except Exception:
                    pass  # preserve original exception; client already detached
            raise
        self._backoff.reset()
        self.health.success()
        return result

    async def get_calendar_events(self, *args, **kwargs):
        return await self._call("get_calendar_events", *args, **kwargs)

    async def create_calendar_event(self, *args, **kwargs):
        return await self._call("create_calendar_event", *args, **kwargs)

    async def update_calendar_event(self, *args, **kwargs):
        return await self._call("update_calendar_event", *args, **kwargs)

    async def delete_calendar_event(self, *args, **kwargs):
        return await self._call("delete_calendar_event", *args, **kwargs)
