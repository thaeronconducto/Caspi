"""Read-only Canvas student data."""

from dataclasses import dataclass, field
from datetime import datetime
from urllib.parse import quote

from yarl import URL

from .core import State, Task, clean


def timestamp(value):
    return int(datetime.fromisoformat(value).timestamp()) if value else None


def assignment(base, cid, row):
    aid = int(row["id"])
    submission = row.get("submission") or {}
    submitted = timestamp(submission.get("submitted_at"))
    redo = bool(submission.get("redo_request"))
    types = set(row.get("submission_types") or [])
    external = not types or types.issubset({"external_tool", "on_paper", "none", "not_graded"})
    if submission.get("excused"):
        status = "excused"
    elif redo:
        status = "redo"
    elif submitted or submission.get("workflow_state") == "submitted":
        status = "submitted"
    elif external or submission.get("workflow_state") != "unsubmitted":
        status = "unknown"
    else:
        status = "pending"
    return Task(
        f"{cid}-{aid}",
        cid,
        row["name"],
        f"{base}/courses/{cid}/assignments/{aid}",
        timestamp(row.get("due_at")),
        timestamp(row.get("lock_at")),
        row.get("can_submit"),
        status,
        submitted,
    )


class CanvasError(Exception):
    """Safe to show to the student. Never include response bodies or request headers."""


class AccessDenied(CanvasError):
    pass


@dataclass
class Snapshot:
    student: int
    courses: dict = field(default_factory=dict)
    tasks: dict = field(default_factory=dict)
    feed: dict = field(default_factory=dict)
    restricted: list = field(default_factory=list)
    calendar_entries: int | None = None


class Canvas:
    def __init__(self, session, base, token):
        self.session = session
        origin = URL(base)
        if (
            origin.scheme != "https"
            or not origin.host
            or origin.user
            or str(origin.origin()) != base.rstrip("/")
        ):
            raise ValueError("CANVAS_URL must be the school's HTTPS origin, without a path.")
        self.base = str(origin.origin())
        self.headers = {"Authorization": f"Bearer {token}"}

    async def get(self, path, params=None, single=False):
        url = URL(self.base + "/api/v1" + path)
        if not single:
            url = url.update_query(per_page=100)
        if params:
            url = url.update_query(params)
        result = []
        seen = set()
        while url:
            if (
                str(url.origin()) != self.base
                or url.user
                or not url.path.startswith("/api/v1/")
                or url in seen
            ):
                raise CanvasError("Invalid Canvas pagination link.")
            seen.add(url)
            async with self.session.get(url, headers=self.headers, allow_redirects=False) as resp:
                if resp.status == 401:
                    raise CanvasError("Canvas authorization expired or was denied.")
                if resp.status in (403, 404):
                    raise AccessDenied("Canvas access unavailable for this resource.")
                if resp.status != 200:
                    raise CanvasError(f"Canvas returned HTTP {resp.status}.")
                data = await resp.json()
                if single:
                    return data
                if not isinstance(data, list):
                    raise CanvasError("Unexpected Canvas response.")
                result.extend(data)
                link = resp.links.get("next")
                url = url.join(URL(link["url"])) if link else None
        return result

    async def read(self, state: State, now):
        profile = await self.get("/users/self/profile", single=True)
        student = int(profile["id"])
        if state.student and student != state.student:
            raise CanvasError("Canvas account changed. Use a separate data directory.")
        snap = Snapshot(student)
        courses = await self.get(
            "/courses",
            {"enrollment_state": "active", "enrollment_type": "student", "state[]": "available"},
        )
        for course in courses:
            cid = str(int(course["id"]))
            if "name" not in course and "course_code" not in course:
                continue
            snap.courses[cid] = clean(course.get("course_code") or course.get("name") or cid)
            path = f"/courses/{cid}"
            rows = await self.get(
                path + "/assignments",
                {"include[]": "submission", "override_assignment_dates": "true"},
            )
            for row in rows:
                task = assignment(self.base, cid, row)
                if (
                    task.status not in ("submitted", "excused")
                    and task.due
                    and task.due <= now
                    and not task.closed(now)
                ):
                    try:
                        extra = await self.get(
                            path + f"/assignments/{int(row['id'])}",
                            {"include[]": "can_submit"},
                            single=True,
                        )
                        task = assignment(self.base, cid, row | extra)
                    except AccessDenied:
                        task.eligible = None
                snap.tasks[task.key] = task
            await self.updates(snap, cid, now)
        for thread in await self.optional(snap, "inbox", "/conversations"):
            key = "inbox:" + str(int(thread["id"]))
            snap.feed[key] = {
                "kind": "Inbox",
                "name": "New Canvas message",
                "url": self.base + "/conversations",
                "version": thread.get("last_message_at"),
                "course": "",
            }
        return snap

    async def optional(self, snap, kind, path, params=None):
        try:
            return await self.get(path, params)
        except AccessDenied:
            snap.restricted.append(kind)
            return []

    async def updates(self, snap, cid, now):
        path = f"/courses/{cid}"
        home = self.base + path

        async def listed(kind, params=None):
            return await self.optional(snap, f"{cid}/{kind}", path + "/" + kind, params)

        def add(kind, key, name, url, version=None):
            snap.feed.setdefault(
                f"{cid}:{kind}:{key}",
                {"kind": kind, "name": clean(name), "course": cid, "url": url, "version": version},
            )

        for a in await self.optional(
            snap,
            cid + "/announcements",
            "/announcements",
            {"context_codes[]": "course_" + cid, "active_only": "true"},
        ):
            aid = int(a["id"])
            add(
                "Announcement",
                aid,
                a["title"],
                f"{home}/discussion_topics/{aid}",
                a.get("updated_at") or a.get("posted_at"),
            )
        for f in await listed("files"):
            if f.get("hidden_for_user") or f.get("locked_for_user"):
                continue
            fid = int(f["id"])
            add("File", fid, f["display_name"], f"{home}/files/{fid}", f.get("updated_at"))
        for p in await listed("pages"):
            slug = quote(str(p["url"]), safe="-_")
            add(
                "Page",
                p.get("page_id", slug),
                p["title"],
                home + "/pages/" + slug,
                p.get("updated_at"),
            )
        for topic in await listed("discussion_topics"):
            if topic.get("is_announcement"):
                continue
            tid = int(topic["id"])
            add(
                "Discussion",
                tid,
                topic["title"],
                f"{home}/discussion_topics/{tid}",
                topic.get("last_reply_at"),
            )
        for quiz in await listed("quizzes"):
            if f"{cid}-{quiz.get('assignment_id')}" in snap.tasks:
                continue
            qid = int(quiz["id"])
            url = f"{home}/quizzes/{qid}"
            if quiz.get("due_at") or quiz.get("lock_at"):
                task = assignment(
                    self.base, cid, quiz | {"name": quiz["title"], "submission": None}
                )
                task.key = f"{cid}-q{qid}"
                task.url = url
                task.status = "unknown"
                snap.tasks[task.key] = task
            else:
                add("Quiz", qid, quiz["title"], url, quiz.get("updated_at"))
        for module in await listed("modules", {"include[]": "items"}):
            mid = int(module["id"])
            add("Module", mid, module["name"], f"{home}/modules#module_{mid}")
            entries = module.get("items")
            if entries is None or len(entries) < module.get("items_count", 0):
                entries = await listed(f"modules/{mid}/items")
            for item in entries:
                kind = item.get("type")
                if kind == "SubHeader":
                    continue
                obj = item.get("content_id")
                if kind == "Assignment" and f"{cid}-{obj}" in snap.tasks:
                    continue
                if kind == "Discussion" and f"{cid}:Discussion:{obj}" in snap.feed:
                    continue
                if kind == "Quiz" and f"{cid}-q{obj}" in snap.tasks:
                    continue
                add(
                    kind or "Material",
                    obj or item["id"],
                    item["title"],
                    f"{home}/modules/items/{int(item['id'])}",
                )
