"""Reconcile one student's Canvas data with private Discord destinations."""

import logging
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256

from .canvas import CanvasError
from .core import DAY, Notice, dashboard, detail, local, notices, summary

logger = logging.getLogger(__name__)


def feed_line(state, item):
    name = state.courses.get(item["course"], "Canvas")
    return f"**{name}** · {item['kind']} · [{item['name']}]({item['url']})"


def differences(state, snap, now):
    if not state.checked:
        return
    grouped = defaultdict(list)
    for key, t in snap.tasks.items():
        if state.muted.get(t.course) or state.controls.get(key, {}).get("mute"):
            continue
        old = state.tasks.get(key)
        if not old:
            label = "New coursework"
        elif old.status != "redo" and t.status == "redo":
            label = "Redo requested"
        elif old.due != t.due or old.close != t.close or old.date_only != t.date_only:
            label = "Dates changed"
        elif old.status != "submitted" and t.status == "submitted":
            label = "Submission received"
        elif old.name != t.name:
            label = "Assignment updated"
        else:
            continue
        route = "dm" if label == "Submission received" else "course-updates"
        body = detail(snap_view(snap), t, now)
        if state.calendar_only and label == "Dates changed":
            body += f" · previously {old.due_text()}"
        grouped[route, label].append(body)
    for key, item in snap.feed.items():
        if state.muted.get(item["course"]) or state.feed.get(key) == item:
            continue
        route, label = {
            "Inbox": ("dm", "Canvas inbox"),
            "Discussion": ("dm", "Discussion activity"),
            "Announcement": ("announcements", "Course announcements"),
        }.get(item["kind"], ("course-updates", "Course updates"))
        grouped[route, label].append(feed_line(snap, item))
    for (route, label), lines in grouped.items():
        for pos in range(0, len(lines), 8):
            body = "\n".join(lines[pos : pos + 8])
            key = sha256(f"{state.checked}-{label}-{body}".encode()).hexdigest()
            yield Notice(key, label, body, route, silent=local(now).hour < 6)


def snap_view(snap):
    from .core import State

    return State(courses=snap.courses)


def calendar_coverage(snapshot):
    total = snapshot.calendar_entries
    untimed = sum(t.date_only for t in snapshot.tasks.values())
    entries = ""
    if total is not None:
        entries = f"{total} calendar {'entry' if total == 1 else 'entries'} · "
    count = len(snapshot.tasks)
    return (
        f"{entries}{count} dated {'requirement' if count == 1 else 'requirements'}"
        f" · {untimed} without an exact time"
    )


def status(state, now):
    mode = state.mode(now).title()
    last = f"<t:{state.checked}:R>" if state.checked else "never"
    note = (
        f"\nLimited access · {len(state.restricted)} course feeds. See /status."
        if state.restricted
        else ""
    )
    if state.calendar_only:
        note += "\nCalendar only · Check submission status in Canvas. Use /work to mark done."
    if state.error:
        note += f"\n⚠️ Stale · {state.error}"
    if state.delivery_error:
        note += "\n⚠️ Some notifications could not be delivered. See /status."
    source = "course calendars" if state.calendar_only else "courses"
    return f"**{mode}** · {len(state.courses)} {source} · Last check {last}{note}"


class Monitor:
    def __init__(self, state, canvas, output, save):
        self.state, self.canvas, self.output, self.save = state, canvas, output, save

    async def once(self, message, now):
        if message.key in self.state.sent:
            return
        try:
            await self.output.publish(message)
        except Exception as error:  # noqa: BLE001 - keep the background monitor alive and report failures without credentials
            logger.warning(
                "Discord delivery failed for %s (%s)", message.route, type(error).__name__
            )
            self.state.delivery_error = (
                "Check Discord channel permissions and allow direct messages."
            )
            return False
        self.state.sent[message.key] = now
        self.save()
        return True

    async def refresh(self, now):
        await self.output.update(status(self.state, now) + "\n\n" + dashboard(self.state, now))
        self.save()

    async def tick(self, now):
        s = self.state
        mode = s.mode(now)
        if mode == "paused":
            s.last_mode = mode
            self.save()
            await self.refresh(now)
            return
        s.delivery_error = ""
        try:
            snap = await self.canvas.read(s, now)
        except Exception as error:  # noqa: BLE001 - keep the background monitor alive and report failures without credentials
            s.failed_since = s.failed_since or now
            s.error = (
                str(error)
                if isinstance(error, CanvasError)
                else "Canvas check failed. Retrying automatically."
            )
            logger.warning("Canvas refresh failed (%s)", type(error).__name__)
            self.save()
            await self.once(
                Notice(f"failure:{s.failed_since}", "Canvas needs attention", status(s, now), "dm"),
                now,
            )
            await self.refresh(now)
            return

        recovering = bool(s.failed_since)
        returning = mode == "active" and (s.last_mode != "active" or recovering)
        starting = not s.checked
        s.error, s.failed_since = "", 0
        if mode == "active" and not returning:
            s.pending.extend(asdict(m) for m in differences(s, snap, now))
        elif s.checked:
            for key, item in snap.feed.items():
                if item != s.feed.get(key):
                    s.missed_changes[key] = True
        for key, t in snap.tasks.items():
            if t.status in ("submitted", "redo", "excused"):
                s.controls.get(key, {}).pop("done", None)
        s.courses, s.tasks, s.feed = snap.courses, snap.tasks, snap.feed
        s.calendar_entries = snap.calendar_entries
        s.student, s.restricted, s.checked = snap.student, snap.restricted, now
        s.sent = {k: v for k, v in s.sent.items() if now - v < 60 * DAY}
        if returning:
            updates = [
                feed_line(s, s.feed[k])
                for k in s.missed_changes
                if k in s.feed and not s.muted.get(s.feed[k]["course"])
            ]
            body = summary(s, now)
            if updates:
                body += (
                    "\n\n**While away · "
                    + str(len(updates))
                    + " updates**\n"
                    + "\n".join(updates[:5])
                )
            title = "Canvas connected again" if recovering else "Welcome back"
            s.pending.append(
                asdict(Notice(f"resume:{now}", title, body, "dm", silent=local(now).hour < 6))
            )
            s.missed_changes.clear()
            s.sent[local(now).strftime("recap:%Y%m%d%H")] = now
        # The dashboard and catch-up summary cover old misses. Never replay a backlog
        # of individual overdue alerts after setup, a break or an outage.
        if returning or starting:
            for msg in notices(s, now):
                if ":late:" in msg.key or (returning and ":24h:" in msg.key):
                    s.sent[msg.key] = now
        s.last_mode = mode
        self.save()
        if mode == "active":
            for entry in s.pending.copy():
                if entry["key"] in s.sent or await self.once(Notice(**entry), now):
                    s.pending.remove(entry)
        for message in notices(s, now):
            await self.once(message, now)
        await self.refresh(now)
