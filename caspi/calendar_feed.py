"""Read an explicitly supplied Canvas iCalendar subscription without API credentials."""

import re
from datetime import datetime, time
from hashlib import sha256

from icalendar import Calendar
from yarl import URL

from .canvas import CanvasError, Snapshot
from .core import MANILA, Task, clean

MAX_BYTES = 8 * 1024 * 1024


def private_url(base, value):
    """Limit requests to the configured school and never echo an invalid secret."""
    try:
        url = URL(value)
        if (
            url.scheme == "https"
            and url.user is None
            and str(url.origin()) == base
            and re.fullmatch(r"/feeds/calendars/[a-zA-Z0-9._~-]+\.ics", url.raw_path)
            and not url.fragment
        ):
            return url
    except ValueError:
        pass
    raise CanvasError("Copy the HTTPS Calendar Feed .ics link from the same school as CANVAS_URL.")


def coursework(base, event):
    # Canvas exports other events (including personal appointments) alongside work.
    # Rebuild links from numeric IDs only, never forwarding raw URLs or descriptions.
    uid = str(event.get("UID", ""))
    url = URL(str(event.get("URL", "")))
    direct = re.fullmatch(r"/courses/(\d+)/(assignments|quizzes)/(\d+)/?", url.path)
    fragment = re.fullmatch(r"(assignment|quiz)_(\d+)", url.fragment)
    canvas_id = re.fullmatch(
        r"event-(assignment|sub-assignment|assignment-override|quiz)-(\d+)", uid
    )
    if not (direct or fragment or canvas_id) or str(event.get("STATUS", "")).upper() == "CANCELLED":
        return None
    if direct:
        course, kind, item = direct.groups()
    else:
        context = re.search(r"\bcourse_(\d+)\b", url.query.get("include_contexts", ""))
        course = context[1] if context else None
        source = fragment or canvas_id
        kind = "quizzes" if source[1] == "quiz" else "assignments"
        item = source[2] if fragment or source[1] in ("assignment", "quiz") else None
    name = str(event.get("SUMMARY", "Coursework"))
    suffix = re.search(r"\s+\[([^\[\]]+)\]\s*$", name)
    label = clean(suffix[1]) if suffix else f"Course {course}" if course else "Canvas"
    if suffix:
        name = name[: suffix.start()]
    cid = course or sha256(label.encode()).hexdigest()[:16]
    link = f"{base}/courses/{course}/{kind}/{item}" if course and item else base + "/calendar"
    # Checkpoints for one parent assignment have distinct UIDs.
    identity = (
        uid
        if canvas_id and canvas_id[1] == "sub-assignment"
        else f"{cid}:{kind}:{item}"
        if item
        else uid
    )
    key = "calendar-" + sha256(identity.encode()).hexdigest()[:24]
    start = event.decoded("DTSTART")
    date_only = not isinstance(start, datetime)
    if date_only:
        start = datetime.combine(start, time(23, 59), MANILA)
    elif start.tzinfo is None:
        start = start.replace(tzinfo=MANILA)
    return label, Task(
        key,
        cid,
        clean(name),
        link,
        int(start.timestamp()),
        None,
        None,
        "unknown",
        None,
        date_only=date_only,
    )


class CalendarFeed:
    def __init__(self, session, base, value):
        self.session = session
        self.base = base
        self._url = private_url(base, value)
        # Keep feed-based installations distinct from numeric Canvas API accounts.
        self.student = -int(sha256(str(self._url).encode()).hexdigest()[:15], 16)

    async def read(self, state, now):
        if state.student and state.student != self.student:
            raise CanvasError("Calendar source changed. Choose a separate DATA_DIR for this feed.")
        body = bytearray()
        async with self.session.get(self._url, allow_redirects=False) as response:
            if response.status != 200:
                raise CanvasError(
                    f"Calendar feed unavailable (HTTP {response.status}). Check the subscription in Canvas."
                )
            async for chunk in response.content.iter_chunked(65536):
                body.extend(chunk)
                if len(body) > MAX_BYTES:
                    raise CanvasError("Calendar response exceeds 8 MiB.")
        if not body.strip().endswith(b"END:VCALENDAR"):
            raise CanvasError(
                "Expected an iCalendar subscription. Copy the Canvas Calendar Feed link again."
            )
        snap = Snapshot(self.student)
        try:
            cal = Calendar.from_ical(bytes(body))
            events = cal.walk("VEVENT")
            snap.calendar_entries = len(events)
            for event in events:
                match = coursework(self.base, event)
                if match:
                    name, task = match
                    snap.courses[task.course] = name
                    snap.tasks[task.key] = task
        except (KeyError, ValueError, TypeError, AttributeError, OverflowError):
            raise CanvasError(
                "Unable to read this calendar. Check the Calendar Feed in Canvas."
            ) from None
        return snap
