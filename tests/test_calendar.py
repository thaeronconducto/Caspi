"""Synthetic Canvas feeds. No network, tokens or student records."""

from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, MagicMock

from caspi.calendar_feed import CalendarFeed
from caspi.canvas import CanvasError
from caspi.core import State, dashboard, notices
from caspi.service import Monitor

from .test_flow import at

BASE = "https://dlsu.instructure.com"
FEED = BASE + "/feeds/calendars/user_fake_private_link.ics"


def calendar(date="20261207T020000Z"):
    return f"""BEGIN:VCALENDAR
VERSION:2.0
PRODID:-//Caspi//Test//EN
BEGIN:VEVENT
UID:event-assignment-45
DTSTART:{date}
DTEND:{date}
SUMMARY:Programming pro
 ject [CCPROG3]
DESCRIPTION:Do not publish
URL;VALUE=URI:{BASE}/calendar?include_contexts=course_23&month=12&year=2026#assignment_45
END:VEVENT
BEGIN:VEVENT
UID:event-calendar-event-89
DTSTART:20261210T060000Z
SUMMARY:Office hours [CCPROG3]
END:VEVENT
END:VCALENDAR
""".replace("\n", "\r\n").encode()


def session(body):
    session = MagicMock()
    response = session.get.return_value.__aenter__.return_value
    response.status = 200
    response.content = MagicMock()
    response.content.iter_chunked.return_value.__aiter__.return_value = [body]
    return session


class CalendarCheck(IsolatedAsyncioTestCase):
    async def test_canvas_deadline_and_private_manual_completion(self):
        api = session(calendar())
        source = CalendarFeed(api, BASE, FEED)
        state = State()
        out = AsyncMock()
        monitor = Monitor(state, source, out, lambda: None)
        await monitor.tick(at(minute=20))
        page = out.update.call_args.args[0]
        self.assertIn("Calendar only", page)
        self.assertIn("Programming project", page)
        self.assertNotIn("Office hours", page)
        self.assertIn("Check in Canvas", page)
        self.assertIn(BASE + "/courses/23/assignments/45", page)
        self.assertNotIn("fake_private_link", str(state))
        self.assertNotIn("Do not publish", str(state))
        self.assertEqual(len(state.tasks), 1)
        t = next(iter(state.tasks.values()))
        self.assertEqual(t.due, at(hour=10))
        self.assertEqual(state.courses[t.course], "CCPROG3")
        self.assertTrue(any(c.args[0].ping for c in out.publish.call_args_list))
        state.act(t.key, "done", at())
        self.assertIn("Manually completed", dashboard(state, at()))
        self.assertFalse(list(notices(state, at(minute=22))))
        self.assertFalse(api.get.call_args.kwargs["allow_redirects"])
        self.assertNotIn("Authorization", api.get.call_args.kwargs.get("headers", {}))

    async def test_past_date_is_not_a_missed_submission(self):
        state = State()
        monitor = Monitor(
            state, CalendarFeed(session(calendar()), BASE, FEED), AsyncMock(), lambda: None
        )
        await monitor.tick(at(hour=11))
        page = dashboard(state, at(hour=11))
        self.assertIn("Past dates", page)
        self.assertNotIn("Overdue", page)
        self.assertNotIn("still open", page)
        self.assertNotIn("Programming project", next(notices(state, at(hour=12))).body)

    async def test_all_day_coursework_has_no_invented_hourly_alert(self):
        body = calendar().replace(b"DTSTART:20261207T020000Z", b"DTSTART;VALUE=DATE:20261207")
        state = State()
        await Monitor(
            state, CalendarFeed(session(body), BASE, FEED), AsyncMock(), lambda: None
        ).tick(at())
        self.assertIn("time unknown", dashboard(state, at()))
        self.assertFalse(any(m.ping for m in notices(state, at(hour=23, minute=1))))

    async def test_revised_deadline_still_links_to_same_coursework(self):
        api = session(calendar())
        out = AsyncMock()
        state = State()
        app = Monitor(state, CalendarFeed(api, BASE, FEED), out, lambda: None)
        await app.tick(at())
        key = next(iter(state.tasks))
        api.get.return_value.__aenter__.return_value.content.iter_chunked.return_value.__aiter__.return_value = [
            calendar("20261209T090000Z")
        ]
        await app.tick(at(minute=6))
        self.assertEqual(state.tasks[key].due, at(9, 17))
        self.assertTrue(any(c.args[0].title == "Dates changed" for c in out.publish.call_args_list))

    async def test_reject_invalid_or_unrelated_feed_without_echoing_it(self):
        for bad in (
            FEED.replace("https:", "http:"),
            FEED.replace("dlsu.", "other."),
            BASE + "/api/v1/secret.ics",
        ):
            with self.assertRaises(CanvasError) as error:
                CalendarFeed(None, BASE, bad)
            self.assertNotIn(bad, str(error.exception))
        with self.assertRaises(CanvasError):
            await CalendarFeed(session(b"<html>Login</html>"), BASE, FEED).read(State(), at())

    async def test_check_calendar_takes_no_api_token_and_prints_only_counts(self):
        import asyncio
        import os
        import sys
        from io import StringIO
        from unittest.mock import patch

        from caspi.__main__ import main

        with (
            patch.dict(os.environ, {"CANVAS_CALENDAR_URL": FEED, "CANVAS_URL": BASE}, clear=True),
            patch.object(sys, "argv", ["caspi", "--check-calendar"]),
            patch("aiohttp.ClientSession") as client,
            patch("sys.stdout", new_callable=StringIO) as result,
        ):
            client.return_value.__aenter__.return_value = session(calendar())
            await asyncio.to_thread(main)
            self.assertIn("Calendar connected", result.getvalue())
            self.assertNotIn("private_link", result.getvalue())
            self.assertNotIn("Programming project", result.getvalue())
