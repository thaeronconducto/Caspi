from datetime import datetime
from unittest import TestCase
from zoneinfo import ZoneInfo

from caspi.canvas import assignment
from caspi.core import State, dashboard


def at(day=7, hour=9, minute=0):
    return int(datetime(2026, 12, day, hour, minute, tzinfo=ZoneInfo("Asia/Manila")).timestamp())


def project(**overrides):
    data = {
        "id": 502,
        "name": "Programming project",
        "due_at": "2026-12-06T15:59:00Z",
        "lock_at": "2026-12-08T09:00:00Z",
        "can_submit": True,
        "submission_types": ["online_upload"],
        "submission": {"workflow_state": "unsubmitted"},
    }
    return assignment("https://dlsu.instructure.com", "23", data | overrides)


def student(*items):
    return State(courses={"23": "CCPROG3"}, tasks={t.key: t for t in items}, checked=at())


class Weekend(TestCase):
    def test_returns_on_monday_and_can_still_submit(self):
        page = dashboard(student(project()), at())
        self.assertIn("Overdue", page)
        self.assertIn("Programming project", page)
        self.assertIn("still open", page)
        self.assertIn("https://dlsu.instructure.com/courses/23/assignments/502", page)

    def test_only_a_recorded_attempt_moves_work_to_recent_submissions(self):
        submitted = project(
            submission={"workflow_state": "submitted", "submitted_at": "2026-12-07T00:30:00Z"}
        )
        page = dashboard(student(submitted), at())
        self.assertIn("Recently submitted", page)
        self.assertNotIn("Overdue", page)
        self.assertIn(
            "Check in Canvas", dashboard(student(project(can_submit=None, submission=None)), at())
        )
        self.assertIn(
            "Redo",
            dashboard(
                student(
                    project(
                        submission={"submitted_at": "2026-12-01T14:00:00Z", "redo_request": True}
                    )
                ),
                at(),
            ),
        )


class Clock(TestCase):
    def test_silent_recap_and_separate_urgent_alert_then_no_duplicate(self):
        from caspi.core import notices

        state = student(project(due_at="2026-12-06T20:00:00Z"))
        messages = list(notices(state, at(hour=3)))
        self.assertEqual([(m.silent, m.ping) for m in messages], [(True, False), (False, True)])
        for msg in messages:
            state.sent[msg.key] = at(hour=3)
        self.assertEqual(list(notices(state, at(hour=3, minute=3))), [])

    def test_scheduled_break_and_temporary_quiet_survive_a_restart(self):
        from tempfile import TemporaryDirectory

        from caspi.core import Storage, notices

        with TemporaryDirectory() as d:
            db = Storage(d, 42, "https://dlsu.instructure.com")
            state = student(project(due_at="2026-12-07T02:00:00Z"))
            state.set_mode("paused", at(), days=[5, 6])
            self.assertEqual(state.mode(at(6)), "paused")
            self.assertEqual(list(notices(state, at(6))), [])
            state.set_mode("quiet", at(), minutes=60)
            db.save(state)
            back = db.load()
            self.assertEqual([m.title for m in notices(back, at())], ["Due within an hour"])
            self.assertEqual(back.mode(at(hour=10)), "active")
            self.assertEqual(back.mode(at(12)), "paused")
            with self.assertRaises(ValueError):
                Storage(d, 99, "https://dlsu.instructure.com").load()

    def test_mute_snooze_and_manual_completion_do_not_create_canvas_receipt(self):
        from caspi.core import notices

        task = project(submission_types=["on_paper"], submission=None)
        state = student(task)
        state.muted["23"] = True
        self.assertIn("Programming project", dashboard(state, at()))
        self.assertFalse(any("Programming project" in msg.body for msg in notices(state, at())))
        for recap in notices(state, at()):
            state.sent[recap.key] = at()
        state.muted.clear()
        state.act(task.key, "snooze", at(), minutes=15)
        self.assertEqual(list(notices(state, at(minute=12))), [])
        self.assertTrue(list(notices(state, at(minute=16))))
        state.act(task.key, "done", at())
        self.assertIn("Manually completed", dashboard(state, at()))
        self.assertNotIn("Recently submitted", dashboard(state, at()))
        self.assertEqual(list(notices(state, at(minute=16))), [])
        state.act(task.key, "restore", at())
        state.overdue = False
        self.assertEqual(list(notices(state, at(minute=16))), [])


class Demo(TestCase):
    def test_demo_runs_without_credentials(self):
        import os
        import subprocess
        import sys

        demo = subprocess.run(
            [sys.executable, "-m", "caspi", "--demo"],
            env={"PATH": os.environ["PATH"]},
            text=True,
            capture_output=True,
            check=False,
        )
        self.assertEqual(demo.returncode, 0, demo.stderr)
        self.assertIn("still open", demo.stdout)
        self.assertIn("Next 7 days", demo.stdout)
        self.assertIn("Recently submitted", demo.stdout)
        self.assertIn("SILENT", demo.stdout)


class Health(TestCase):
    def test_watchdog_reports_hung_worker_and_failed_canvas_even_if_discord_is_up(self):
        from pathlib import Path
        from tempfile import TemporaryDirectory

        from caspi.health import healthy, heartbeat

        with TemporaryDirectory() as root:
            path = Path(root)
            self.assertFalse(healthy(path, at()))
            heartbeat(path, at(), True)
            self.assertTrue(healthy(path, at(minute=3)))
            self.assertFalse(healthy(path, at(minute=11)))
            heartbeat(path, at(minute=11), False)
            self.assertFalse(healthy(path, at(minute=12)))
