
from datetime import datetime, time, timedelta, timezone

OWNERSHIP_MARKER = "managed-by: skylight-cgm-bridge"


def get_category_ids(event):
    if event.category_ids:
        return [str(cid) for cid in event.category_ids]

    if event.category_id:
        return [str(event.category_id)]

    return []


def all_day_boundaries(day):
    start = datetime.combine(
        day, time.min, tzinfo=timezone.utc
    )

    end = datetime.combine(
        day + timedelta(days=1),
        time.min,
        tzinfo=timezone.utc
    )

    return start.isoformat(), end.isoformat()


class CalendarManager:


    def __init__(
        self,
        skylight,
        frame_id,
        timezone_name,
        category_ids,
        marker=OWNERSHIP_MARKER,
        recognized_category_sets=None
    ):
        self.skylight = skylight
        self.frame_id = frame_id
        self.timezone_name = timezone_name

        # Default categories used when creating new events.
        self.category_ids = [
            str(cid) for cid in category_ids
        ]

        self.marker = marker

        if not self.category_ids:
            raise ValueError("Category IDs are required.")

        if not self.marker:
            raise ValueError("Ownership marker is required.")

        # Exact category assignments accepted during recovery.
        self.recognized_category_sets = {
            frozenset(self.category_ids)
        }

        for assignment in recognized_category_sets or []:
            if not isinstance(assignment, (list, tuple, set, frozenset)):
                raise ValueError(
                    "Category assignment must be a collection."
                )

            if not assignment:
                raise ValueError(
                    "Category assignment cannot be empty."
                )

            self.recognized_category_sets.add(
                frozenset(str(cid) for cid in assignment)
            )

    async def get_events(self, day):
        return await self.skylight.get_calendar_events(
            self.frame_id,
            date_min=day.isoformat(),
            date_max=(
                day + timedelta(days=1)
            ).isoformat(),
            timezone=self.timezone_name,
            include=["categories"]
        )


    def validate_event(self, event, day):
        if event.description != self.marker:
            raise RuntimeError("Ownership marker mismatch.")

        if not event.all_day:
            raise RuntimeError("Event is not all-day.")

        if (
            event.starts_at is None
            or event.starts_at.date() != day
        ):
            raise RuntimeError("Event date mismatch.")

        actual_categories = frozenset(
            get_category_ids(event)
        )

        if actual_categories not in self.recognized_category_sets:
            raise RuntimeError("Event category mismatch.")

    async def find_event(self, day):
        events = await self.get_events(day)

        managed = [
            event for event in events
            if event.description == self.marker
        ]

        if len(managed) > 1:
            raise RuntimeError(
                f"Multiple managed events found for {day}."
            )

        if not managed:
            return None

        event = managed[0]
        self.validate_event(event, day)

        return event

    async def ensure_event(self, day, summary):
        existing = await self.find_event(day)

        if existing is not None:
            return existing

        starts_at, ends_at = all_day_boundaries(day)

        created = await self.skylight.create_calendar_event(
            self.frame_id,
            summary=summary,
            description=self.marker,
            starts_at=starts_at,
            ends_at=ends_at,
            all_day=True,
            timezone=self.timezone_name,
            category_ids=self.category_ids,
            kind="standard"
        )

        # Verify the event persisted correctly.
        verified = await self.find_event(day)

        if (
            verified is None
            or str(verified.id) != str(created.id)
        ):
            raise RuntimeError(
                "New event could not be verified."
            )

        return verified

    async def delete_event(self, day, expected_id):
        # Rediscover and validate before deleting.
        event = await self.find_event(day)

        if event is None:
            return False

        if str(event.id) != str(expected_id):
            raise RuntimeError("Event ID mismatch.")

        await self.skylight.delete_calendar_event(
            self.frame_id,
            str(event.id)
        )

        # Verify deletion.
        if await self.find_event(day) is not None:
            raise RuntimeError("Event deletion failed.")

        return True

    async def rollover(
        self,
        previous_day,
        previous_event_id,
        current_day,
        summary
    ):
        if current_day <= previous_day:
            raise ValueError(
                "New date must be after previous date."
            )

        # Create or recover the new day's event first.
        current_event = await self.ensure_event(
            current_day,
            summary
        )

        # Never delete the newly created event.
        if str(current_event.id) == str(previous_event_id):
            raise RuntimeError("Unexpected event ID collision.")

        await self.delete_event(
            previous_day,
            previous_event_id
        )

        return current_event

    async def find_expired_events(
        self,
        current_day,
        managed_since
    ):
        if managed_since > current_day:
            raise ValueError(
                "Managed-since date is in the future."
            )

        expired = {}
        cursor = managed_since

        # Retrieve historical events in 30-day batches.
        while cursor < current_day:

            batch_end = min(
                cursor + timedelta(days=30),
                current_day
            )

            events = await self.skylight.get_calendar_events(
                self.frame_id,
                date_min=cursor.isoformat(),
                date_max=batch_end.isoformat(),
                timezone=self.timezone_name,
                include=["categories"]
            )

            for event in events:

                # Ignore events we do not own.
                if event.description != self.marker:
                    continue

                if event.starts_at is None:
                    raise RuntimeError(
                        "Managed event has no start date."
                    )

                event_day = event.starts_at.date()

                # Never include today's or future events.
                if not managed_since <= event_day < current_day:
                    continue

                self.validate_event(event, event_day)

                expired[str(event.id)] = event

            cursor = batch_end

        return sorted(
            expired.values(),
            key=lambda event: event.starts_at
        )

    async def cleanup_expired_events(
        self,
        current_day,
        managed_since,
        dry_run=False
    ):
        expired = await self.find_expired_events(
            current_day,
            managed_since
        )

        # Stop if historical duplicates are detected.
        dates = set()

        for event in expired:
            event_day = event.starts_at.date()

            if event_day in dates:
                raise RuntimeError(
                    f"Multiple managed events for {event_day}."
                )

            dates.add(event_day)

        affected_ids = []

        for event in expired:
            event_id = str(event.id)
            event_day = event.starts_at.date()

            if dry_run:
                affected_ids.append(event_id)
                continue

            deleted = await self.delete_event(
                event_day,
                event_id
            )

            if deleted:
                affected_ids.append(event_id)

        return affected_ids
