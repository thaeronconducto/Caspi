"""Student-facing rules. All times persisted as Unix seconds."""

import json
import os
import re
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

MANILA = ZoneInfo("Asia/Manila")
DAY = 86400


def local(ts):
    return datetime.fromtimestamp(ts, MANILA)


def clean(value, limit=80):
    return (
        re.sub(r"[\[\]()*~<>@#_|\\\x60]", " ", " ".join(str(value).split()))[:limit].strip()
        or "Untitled"
    )


@dataclass
class Task:
    key: str
    course: str
    name: str
    url: str
    due: int | None
    close: int | None
    eligible: bool | None
    status: str
    submitted: int | None
    date_only: bool = False

    def closed(self, now):
        return bool(
            (self.close and self.close <= now)
            or (self.eligible is False and self.due and self.due < now)
        )

    @property
    def deadline(self):
        return min(filter(None, (self.due, self.close)), default=None)

    def past(self, now):
        if not self.deadline:
            return False
        if self.date_only:
            return local(self.deadline).date() < local(now).date()
        return self.deadline <= now

    def due_text(self):
        if self.date_only:
            return local(self.due).strftime("%d %b · time unknown")
        return f"<t:{self.due}:f>"


@dataclass
class State:
    courses: dict = field(default_factory=dict)
    tasks: dict[str, Task] = field(default_factory=dict)
    checked: int = 0
    error: str = ""
    failed_since: int = 0
    delivery_error: str = ""
    pending: list = field(default_factory=list)
    guild: int = 0
    channels: dict = field(default_factory=dict)
    category: int = 0
    share: bool = False
    dashboard_id: int = 0
    dashboard_channel: int = 0
    student: int = 0
    calendar_entries: int | None = None
    feed: dict = field(default_factory=dict)
    restricted: list = field(default_factory=list)
    controls: dict = field(default_factory=dict)
    muted: dict = field(default_factory=dict)
    overdue: bool = True
    sent: dict = field(default_factory=dict)
    hours: list[int] = field(default_factory=lambda: list(range(0, 24, 3)))

    weekly: dict = field(default_factory=dict)
    override: str = ""
    until: int = 0
    missed_changes: dict = field(default_factory=dict)
    last_mode: str = "active"

    @property
    def calendar_only(self):
        # Canvas API student IDs are positive. Calendar feeds use a negative local ID.
        return self.student < 0

    def mode(self, now):
        if self.override and (not self.until or self.until > now):
            return self.override
        return self.weekly.get(str(local(now).weekday()), "active")

    def set_mode(self, mode, now, minutes=0, days=None):
        if mode not in ("paused", "quiet", "active"):
            raise ValueError("Unknown mode")
        if days:
            for day in days:
                self.weekly[str(day)] = mode
        else:
            self.override = mode
            self.until = now + 60 * minutes if minutes else 0
            if mode == "active" and not minutes:
                self.until = int(local(now).replace(hour=0, minute=0, second=0).timestamp()) + DAY

    def act(self, key, action, now, minutes=60):
        if key not in self.tasks:
            raise ValueError("Select a current assignment from /work.")
        prefs = self.controls.setdefault(key, {})
        if action == "snooze":
            prefs["until"] = now + minutes * 60
            for k in list(self.sent):
                if k.startswith(key + ":"):
                    del self.sent[k]
        elif action == "done":
            if self.tasks[key].status != "unknown":
                raise ValueError("Canvas tracks this assignment. Use mute to silence reminders.")
            prefs["done"] = True
        elif action == "mute":
            prefs["mute"] = True
        elif action == "restore":
            self.controls.pop(key, None)
        else:
            raise ValueError("Unknown action.")

    def status(self, t):
        if t.status == "unknown" and self.controls.get(t.key, {}).get("done"):
            return "manual"
        return t.status

    def work_items(self, now):
        """Keep old calendar dates from crowding out upcoming work in autocomplete."""

        def priority(t):
            finished = self.status(t) in ("submitted", "excused", "manual")
            if self.calendar_only and t.past(now):
                return finished, True, -t.deadline
            return finished, False, t.deadline or 10**12

        return sorted(self.tasks.values(), key=priority)


def line(state, t):
    return f"**{clean(state.courses[t.course], 18)}** · [{clean(t.name, 54)}]({t.url})"


def detail(state, t, now):
    info = []
    status = state.status(t)
    if status == "manual":
        info.append("Manually completed")
    elif status == "submitted":
        info.append("Submitted")
        if t.submitted:
            info.append(f"<t:{t.submitted}:R>")
    else:
        if status == "redo":
            info.append("Redo requested")
        if status == "unknown":
            info.append("Check in Canvas")
        if t.due:
            info.append(t.due_text())
        if t.closed(now):
            info.append("Unavailable")
        elif t.due and t.due < now:
            if t.eligible is True:
                info.append("still open")
            elif status != "unknown":
                info.append("Check in Canvas")
        if t.close and t.close > now and t.close != t.due:
            info.append(f"closes <t:{t.close}:R>")
    if state.muted.get(t.course) or state.controls.get(t.key, {}).get("mute"):
        info.append("Muted")
    return line(state, t) + (" · " + " · ".join(info) if info else "")


PAST_DATES = "Past dates · check Canvas"


def sections(state, now, view="dashboard"):
    labels = {
        "dashboard": [
            "Overdue",
            "Today",
            "Next 7 days",
            "No deadline",
            "Recently submitted",
            "Manually completed",
        ],
        "week": ["Overdue", "Today", "Next 7 days"],
        "today": ["Today", "Overdue"],
        "overdue": ["Overdue", "Closed or unavailable"],
        "all": [
            "Overdue",
            "Today",
            "Next 7 days",
            "No deadline",
            "Later",
            "Recently submitted",
            "Manually completed",
            "Closed or unavailable",
        ],
    }[view]
    if state.calendar_only and view in ("dashboard", "overdue", "all"):
        # A past date in the feed does not establish that the student missed the work.
        labels.append(PAST_DATES)
    groups = {}
    today = local(now).date()
    for task in sorted(state.tasks.values(), key=lambda t: t.deadline or 10**12):
        status = state.status(task)
        deadline = task.deadline
        days = (local(deadline).date() - today).days if deadline else None
        if status == "excused":
            continue
        if status == "submitted":
            if not task.submitted or task.submitted < now - 7 * DAY:
                continue
            label = "Recently submitted"
        elif status == "manual":
            label = "Manually completed"
        elif task.closed(now):
            label = "Closed or unavailable"
        elif task.past(now):
            label = "Overdue"
        elif days == 0:
            label = "Today"
        elif days is None:
            label = "No deadline"
        elif days <= 7:
            label = "Next 7 days"
        else:
            label = "Later"
        if state.calendar_only and label == "Overdue":
            label = PAST_DATES
        if label in labels:
            groups.setdefault(label, []).append(task)
    if PAST_DATES in groups:
        groups[PAST_DATES].reverse()
    return [(label, groups[label]) for label in labels if label in groups]


def past_page(state, now, groups, page):
    """Keep every date reachable without overflowing the Discord embed."""
    size = 8
    count = sum(len(items) for _, items in groups)
    if not count:
        return "No items in this view."
    pages = (count + size - 1) // size
    if not 1 <= page <= pages:
        return f"Found {pages} {'page' if pages == 1 else 'pages'}. Use /overdue to start again."
    start = (page - 1) * size
    stop = start + size
    blocks = []
    for label, items in groups:
        rows = [detail(state, t, now) for t in items[max(0, start) : max(0, stop)]]
        if rows:
            blocks.append(f"**{label}  ·  {len(items)}**\n" + "\n".join(rows))
        start -= len(items)
        stop -= len(items)
    if pages > 1:
        hint = f" · /overdue page:{page + 1}" if page < pages else ""
        blocks.append(f"Page {page} of {pages}{hint}")
    return "\n\n".join(blocks)


def dashboard(state, now, view="dashboard", *, page=1):
    blocks = []
    groups = sections(state, now, view)
    if view == "overdue":
        return past_page(state, now, groups, page)
    calendar_home = state.calendar_only and view == "dashboard"
    if calendar_home and not any(label in ("Today", "Next 7 days") for label, _ in groups):
        blocks.append("No upcoming dates to review in the next 7 days on this calendar.")
    older = 0
    for label, items in groups:
        if label == "Recently submitted":
            items.sort(key=lambda t: -t.submitted)
        if calendar_home and label in (PAST_DATES, "Manually completed"):
            cutoff = local(now - 7 * DAY).date()
            recent = [t for t in items if local(t.deadline).date() >= cutoff]
            if label == PAST_DATES:
                older = len(items) - len(recent)
            items = recent
            if not items:
                continue
        rows = [detail(state, t, now) for t in items[: (4 if view == "dashboard" else 16)]]
        if len(items) > len(rows):
            command = "/overdue" if calendar_home and label == PAST_DATES else "/work"
            rows.append(f"+{len(items) - len(rows)} more · use {command}")
        blocks.append(f"**{label}  ·  {len(items)}**\n" + "\n".join(rows))
    if older:
        noun = "date" if older == 1 else "dates"
        blocks.append(f"{older} older {noun} · review with /overdue")
    if len("\n\n".join(blocks)) > 3800:
        fallback = "More coursework · use /work"
        while len("\n\n".join([*blocks, fallback])) > 3800:
            blocks.pop()
        blocks.append(fallback)
    return "\n\n".join(blocks) or "No items in this view."


@dataclass
class Notice:
    key: str
    title: str
    body: str
    route: str = "reminders"
    silent: bool = False
    ping: bool = False


def eligible(state, t, now):
    if state.status(t) in ("excused", "submitted", "manual") or t.closed(now):
        return False
    if state.muted.get(t.course):
        return False
    action = state.controls.get(t.key, {})
    if action.get("mute") or action.get("until", 0) > now:
        return False
    return not (t.past(now) and (state.calendar_only or not state.overdue))


def summary(state, now):
    tasks = sorted(
        (t for t in state.tasks.values() if eligible(state, t, now)),
        key=lambda t: t.deadline or 10**12,
    )
    lines = [detail(state, t, now) for t in tasks[:10]]
    if len(tasks) > 10:
        lines.append(f"+{len(tasks) - 10} more · use /work")
    if state.calendar_only:
        return "Calendar dates · submission status unknown. Use /work to mark done.\n" + (
            "\n".join(lines) or "No upcoming dates with reminders enabled."
        )
    return "\n".join(lines) or "No outstanding work with reminders enabled."


def notices(state, now):
    mode = state.mode(now)
    if mode == "paused":
        return
    clock = local(now)
    recap = clock.strftime("recap:%Y%m%d%H")
    if (
        mode == "active"
        and clock.hour in state.hours
        and clock.minute < 15
        and recap not in state.sent
    ):
        title = {
            0: "Midnight summary",
            3: "Overnight recap",
            6: "Good morning",
            9: "Morning recap",
            12: "Noon recap",
            15: "Afternoon recap",
            18: "Evening recap",
            21: "Evening summary",
        }.get(clock.hour, "Academic recap")
        yield Notice(recap, title, summary(state, now), silent=clock.hour == 3)
    for task in state.tasks.values():
        deadline = task.deadline
        if task.date_only or not deadline or not eligible(state, task, now):
            continue
        left = deadline - now
        if left > DAY or (mode == "quiet" and not 0 < left <= 10800):
            continue
        if left <= 0:
            phase, title = "late", "Overdue · check submission availability"
        elif left <= 3600:
            phase, title = "1h", "Due within an hour"
        elif left <= 10800:
            phase, title = "3h", "Due within three hours"
        else:
            phase, title = "24h", "Due within 24 hours"
        key = f"{task.key}:{deadline}:{phase}:{task.status == 'redo'}"
        if key in state.sent:
            continue
        overnight = clock.hour < 6
        before_morning = deadline <= clock.replace(hour=6, minute=0, second=0).timestamp()
        silent = overnight and not (left > 0 and before_morning)
        yield Notice(
            key, title, detail(state, task, now), silent=silent, ping=phase == "1h" and not silent
        )


class Storage:
    """One private, atomic snapshot per installation. No credentials are stored."""

    def __init__(self, directory, owner, origin):
        root = Path(directory)
        root.mkdir(mode=0o700, parents=True, exist_ok=True)
        self.path = root / "caspi.json"
        self.identity = [owner, origin]

    def save(self, state):
        tmp = self.path.with_suffix(".tmp")
        with open(tmp, "w", opener=lambda p, flags: os.open(p, flags, 0o600)) as file:
            json.dump({"identity": self.identity, "data": asdict(state)}, file)
            file.flush()
            os.fsync(file.fileno())
        os.replace(tmp, self.path)

    def load(self):
        if not self.path.exists():
            return State()
        payload = json.loads(self.path.read_text())
        if payload["identity"] != self.identity:
            raise ValueError("Use a separate data directory for each student and Canvas site.")
        data = payload["data"]
        data["tasks"] = {key: Task(**t) for key, t in data["tasks"].items()}
        return State(**data)
