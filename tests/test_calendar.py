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


class CalendarViews(IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.state = State()
        self.monitor = Monitor(
            self.state, CalendarFeed(session(calendar()), BASE, FEED), AsyncMock(), lambda: None
        )
        await self.monitor.tick(at(minute=20))
        self.project = next(iter(self.state.tasks.values()))

    def add(self, name, date):
        from dataclasses import replace

        self.state.tasks[name] = replace(self.project, key=name, name=name, due=date)

    def test_old_dates_do_not_fill_the_dashboard_or_week(self):
        from caspi.core import DAY

        now = at(23)
        for n in range(23):
            self.add(f"Old task {n}", now - (n + 8) * DAY)
        page = dashboard(self.state, now)
        self.assertIn("No upcoming dates", page)
        self.assertIn("24 older dates", page)
        self.assertIn("/overdue", page)
        self.assertNotIn("Programming project", page)
        for view in ("today", "week"):
            self.assertNotIn("Old task", dashboard(self.state, now, view))
        past = dashboard(self.state, now, "overdue")
        self.assertIn("Past dates", past)
        self.assertLess(past.index("Old task 0]"), past.index("Old task 1]"))
        self.assertNotIn("submitted", past.lower())

    def test_return_after_a_long_weekend(self):
        now = at(14)
        self.add("Friday lab", at(11))
        self.add("Sunday quiz", at(13))
        self.add("Tuesday report", at(15))
        page = dashboard(self.state, now)
        self.assertLess(page.index("Tuesday report"), page.index("Sunday quiz"))
        self.assertLess(page.index("Sunday quiz"), page.index("Friday lab"))
        self.assertIn("Programming project", page)
        self.assertNotIn("Sunday quiz", dashboard(self.state, now, "week"))
        self.assertNotIn("still open", page)
        self.assertNotIn("Sunday quiz", next(notices(self.state, now)).body)

    def test_all_day_item_stays_today_through_last_minute(self):
        self.project.date_only = True
        self.project.due = at(hour=23, minute=59)
        before_midnight = self.project.due + 30
        self.assertIn("Today", dashboard(self.state, before_midnight))
        self.assertIn("Past dates", dashboard(self.state, at(8, 0)))

    async def test_counts_include_other_entries_without_disclosing_personal_events(self):
        from caspi.service import calendar_coverage

        self.project.date_only = True
        text = calendar_coverage(self.state)
        self.assertIn("2 calendar entries", text)
        self.assertIn("1 dated", text)
        self.assertIn("1 without", text)
        self.assertNotIn("Office hours", text)
        self.assertNotIn("Programming project", text)
        self.assertNotIn("fake_private_link", text)

    async def test_date_change_shows_previous_and_new_times(self):
        old = self.project.due
        self.project.due = at(8)
        await self.monitor.tick(at(minute=26))
        msg = next(
            c.args[0]
            for c in self.monitor.output.publish.call_args_list
            if c.args[0].title == "Dates changed"
        )
        self.assertIn(f"<t:{at(8)}:f>", msg.body)
        self.assertIn(f"<t:{old}:f>", msg.body)

    def test_all_24_dates_remain_reachable_in_three_pages(self):
        for n in range(23):
            self.add(f"Task {n}", at(n + 1, 13))
        pages = [dashboard(self.state, at(24), "overdue", page=p) for p in (1, 2, 3)]
        self.assertIn("Page 1 of 3", pages[0])
        self.assertIn("/overdue page:2", pages[0])
        self.assertNotIn("/overdue page:4", pages[2])
        self.assertIn("Task 22]", pages[0])
        for task in self.state.tasks.values():
            self.assertEqual("".join(pages).count("[" + task.name + "]"), 1)
        self.assertIn("3 pages", dashboard(self.state, at(24), "overdue", page=4))

    async def test_getting_a_precise_time_is_a_change_even_if_it_is_2359(self):
        self.project.due = at(hour=23, minute=59)
        self.project.date_only = True
        api = session(calendar("20261207T155900Z"))
        self.monitor.canvas = CalendarFeed(api, BASE, FEED)
        await self.monitor.tick(at(minute=25))
        updates = [
            c.args[0]
            for c in self.monitor.output.publish.call_args_list
            if c.args[0].title == "Dates changed"
        ]
        self.assertEqual(len(updates), 1)
        self.assertIn("previously 07 Dec · time unknown", updates[0].body)
        self.assertIn(f"<t:{at(hour=23, minute=59)}:f>", updates[0].body)
