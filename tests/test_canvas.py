from unittest import IsolatedAsyncioTestCase

from yarl import URL

from caspi.core import State

from .test_flow import at


class Response:
    def __init__(self, payload, status=200, next_page=None):
        self.data, self.status = payload, status
        self.links = {"next": {"url": URL(next_page)}} if next_page else {}

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        pass

    async def json(self):
        return self.data


class API:
    def __init__(self):
        self.requests = []
        self.routes = {
            "/users/self/profile": Response({"id": 12}),
            "/courses": Response(
                [{"id": 23, "course_code": "CCPROG3"}],
                next_page="https://dlsu.instructure.com/api/v1/courses?page=2",
            ),
            "/courses/23/assignments": Response(
                [
                    {
                        "id": 502,
                        "name": "MP",
                        "due_at": "2026-12-06T15:59:00Z",
                        "submission_types": ["online_upload"],
                        "submission": {"workflow_state": "unsubmitted"},
                    }
                ]
            ),
            "/courses/23/assignments/502": Response({"can_submit": True}),
            "/courses/23/files": Response(
                [{"id": 20, "display_name": "Guide", "url": "https://secret.com/?verifier=abc"}]
            ),
            "/courses/23/modules": Response(
                [
                    {
                        "id": 7,
                        "name": "Week 1",
                        "items": [{"type": "File", "content_id": 20, "id": 44, "title": "Guide"}],
                    }
                ]
            ),
            "/conversations": Response(
                [
                    {
                        "id": 7,
                        "last_message_at": "2026-12-05T12:01:00Z",
                        "last_message": "sensitive text",
                    }
                ]
            ),
        }

    def get(self, url, **kw):
        url = URL(url)
        self.requests.append((url, kw))
        if url.query.get("page") == "2":
            return Response([{"id": 24, "course_code": "MATH"}])
        return self.routes.get(url.path.removeprefix("/api/v1"), Response([]))


class Feed(IsolatedAsyncioTestCase):
    async def test_pagination_personal_eligibility_and_no_private_text_or_file_tokens(self):
        from caspi.canvas import Canvas

        api = API()
        snap = await Canvas(api, "https://dlsu.instructure.com", "fake").read(State(), at())
        self.assertEqual(snap.courses, {"23": "CCPROG3", "24": "MATH"})
        self.assertTrue(snap.tasks["23-502"].eligible)
        self.assertNotIn("sensitive text", str(snap))
        self.assertNotIn("verifier", str(snap))
        self.assertEqual(sum(row["name"] == "Guide" for row in snap.feed.values()), 1)
        self.assertTrue(any(row["kind"] == "Inbox" for row in snap.feed.values()))
        self.assertFalse(any("/conversations/" in u.path for u, k in api.requests))

    async def test_first_sync_baselines_then_groups_changes_and_uses_private_routes(self):
        from caspi.canvas import Canvas
        from caspi.service import Monitor

        api = API()
        sink = Out()
        state = State()
        monitor = Monitor(
            state, Canvas(api, "https://dlsu.instructure.com", "fake"), sink, lambda: None
        )
        await monitor.tick(at(minute=20))
        self.assertIn("MP", sink.page)
        self.assertFalse(any("Guide" in m.body for m in sink.log))
        api.routes["/courses/23/files"] = Response(
            [{"id": 21, "display_name": "Lab 1"}, {"id": 22, "display_name": "Lab 2"}]
        )
        api.routes["/conversations"] = Response(
            [{"id": 8, "last_message_at": "2026-12-07T00:20:00Z"}]
        )
        await monitor.tick(at(minute=23))
        await monitor.tick(at(minute=26))
        self.assertEqual([m.route for m in sink.log if "Lab 1" in m.body], ["course-updates"])
        self.assertEqual(sum(m.route == "dm" for m in sink.log), 1)


class Out:
    def __init__(self):
        self.page = ""
        self.log = []

    async def publish(self, message):
        self.log.append(message)

    async def update(self, page):
        self.page = page


class Outages(IsolatedAsyncioTestCase):
    async def test_expired_access_retains_last_dashboard_and_warns_only_once_then_recovers(self):
        from caspi.canvas import Canvas
        from caspi.service import Monitor

        api = API()
        sink = Out()
        s = State()
        app = Monitor(s, Canvas(api, "https://dlsu.instructure.com", "fake"), sink, lambda: None)
        await app.tick(at())
        assignments = api.routes["/courses/23/assignments"]
        api.routes["/courses/23/assignments"] = Response(None, status=401)
        await app.tick(at(minute=3))
        await app.tick(at(minute=6))
        self.assertIn("MP", sink.page)
        self.assertIn("Stale", sink.page)
        self.assertEqual(s.checked, at())
        self.assertEqual(len([x for x in sink.log if x.route == "dm"]), 1)
        api.routes["/courses/23/assignments"] = assignments
        await app.tick(at(minute=9))
        self.assertNotIn("Stale", sink.page)
        self.assertEqual(s.checked, at(minute=9))

    async def test_pause_and_resume_catches_up_in_one_message_not_historical_pings(self):
        from caspi.canvas import Canvas
        from caspi.service import Monitor

        api = API()
        sink = Out()
        s = State()
        app = Monitor(s, Canvas(api, "https://dlsu.instructure.com", "fake"), sink, lambda: None)
        await app.tick(at(minute=1))
        sink.log.clear()
        s.set_mode("paused", at(minute=2), minutes=30)
        api.requests.clear()
        await app.tick(at(minute=8))
        self.assertFalse(api.requests)
        self.assertIn("Paused", sink.page)
        api.routes["/courses/23/assignments"] = Response(
            [
                {
                    "id": i,
                    "name": f"Late {i}",
                    "due_at": "2026-12-07T01:25:00Z",
                    "submission_types": ["online_upload"],
                }
                for i in (10, 11)
            ]
        )
        for idx in (10, 11):
            api.routes[f"/courses/23/assignments/{idx}"] = Response({"can_submit": True})
        api.routes["/announcements"] = Response([{"id": 19, "title": "Office hours"}])
        await app.tick(at(minute=33))
        self.assertEqual(len(sink.log), 1)
        self.assertIn("Late 11", sink.log[0].body)
        self.assertIn("Office hours", sink.log[0].body)
        await app.tick(at(minute=36))
        self.assertEqual(len(sink.log), 1)
