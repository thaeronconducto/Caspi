"""Run with python -m caspi. The demo never reads .env or contacts a server."""

import argparse
import asyncio
import getpass
import logging
import os
import re
import sys
import time
import warnings
from datetime import datetime
from pathlib import Path

import aiohttp
import discord
from dotenv import load_dotenv

from .calendar_feed import CalendarFeed, private_url
from .canvas import Canvas, CanvasError, assignment
from .core import MANILA, State, Storage, dashboard, local, notices
from .service import calendar_coverage


def demo():
    clock = int(datetime(2026, 12, 7, 3, tzinfo=MANILA).timestamp())
    state = State(courses={"1": "CCPROG3", "2": "CCDSALG"}, checked=clock)
    for n, (course, name, due, close, submitted) in enumerate(
        [
            ("1", "Programming project", "2026-12-06T15:59:00Z", "2026-12-08T09:00:00Z", False),
            ("2", "Graph quiz", "2026-12-06T20:00:00Z", None, False),
            ("1", "Lab 6", "2026-12-10T09:00:00Z", None, False),
            ("2", "Reading journal", None, None, False),
            ("1", "Lab 5", "2026-12-05T09:00:00Z", None, True),
        ]
    ):
        record = (
            {"submitted_at": "2026-12-04T08:00:00Z"}
            if submitted
            else {"workflow_state": "unsubmitted"}
        )
        task = assignment(
            "https://canvas.example.org",
            course,
            {
                "id": n + 1,
                "name": name,
                "due_at": due,
                "lock_at": close,
                "can_submit": True,
                "submission": record,
                "submission_types": ["online_upload"],
            },
        )
        state.tasks[task.key] = task

    def plain(text):
        text = re.sub(
            r"<t:(\d+):[Rf]>", lambda m: local(int(m[1])).strftime("%a %d %b %H:%M"), text
        )
        return re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text).replace("**", "")

    print("CASPI   /   Offline sample   /   Monday, 7 December 2026 at 03:00 Manila")
    print("\n#dashboard\n\n" + plain(dashboard(state, clock)))
    print("\n#reminders\n")
    for notice in notices(state, clock):
        print(
            "SILENT" if notice.silent else "MENTION" if notice.ping else "NOTICE", "·", notice.title
        )
    print("\nSample data only. No messages sent.")


async def check(base, token, calendar_url=None):
    async with aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25)) as session:
        if calendar_url:
            snap = await CalendarFeed(session, base, calendar_url).read(State(), int(time.time()))
            print(
                f"Calendar connected · {len(snap.courses)} course calendars · {calendar_coverage(snap)}"
            )
            print(
                "Calendar only. Submission status, undated work and announcements are unavailable."
            )
            return
        snap = await Canvas(session, base, token).read(State(), int(time.time()))
        print(
            f"Canvas connected · {len(snap.courses)} active courses · {len(snap.tasks)} requirements"
        )
        if snap.restricted:
            print("Limited feeds:", ", ".join(snap.restricted))


def numeric(name, default=""):
    value = os.getenv(name) or default
    if not value.isdecimal() or len(value) > 20:
        raise SystemExit(f"Set {name} to a Discord ID in .env.")
    return int(value)


def main():
    parser = argparse.ArgumentParser(description="Personal Canvas reminders for Discord")
    options = parser.add_mutually_exclusive_group()
    options.add_argument("--demo", action="store_true", help="Preview sample coursework offline")
    options.add_argument("--check", action="store_true", help="Check Canvas read access only")
    options.add_argument(
        "--check-calendar",
        action="store_true",
        help="Test a private Canvas Calendar Feed without an API token",
    )
    args = parser.parse_args()
    if args.demo:
        return demo()
    load_dotenv(Path(".env"), interpolate=False)
    base = os.getenv("CANVAS_URL", "https://dlsu.instructure.com").rstrip("/")
    token = os.getenv("CANVAS_TOKEN")
    try:
        Canvas(None, base, token)
    except ValueError:
        raise SystemExit("Set CANVAS_URL to your school's HTTPS origin.") from None
    calendar_url = os.getenv("CANVAS_CALENDAR_URL", "").strip()
    if token and calendar_url and not args.check_calendar:
        raise SystemExit(
            "Configure one source. Leave either CANVAS_TOKEN or CANVAS_CALENDAR_URL empty."
        )
    checking = args.check or args.check_calendar
    calendar_mode = args.check_calendar or bool(calendar_url)
    credential = calendar_url if calendar_mode else token
    if checking and not credential and sys.stdin.isatty():
        label = "Canvas Calendar Feed URL" if calendar_mode else "Canvas test token"
        print(f"Read-only Canvas check for {base}. No Discord messages will be sent.")
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", getpass.GetPassWarning)
                credential = getpass.getpass(f"{label} (hidden, not saved): ").strip()
        except (EOFError, KeyboardInterrupt, getpass.GetPassWarning):
            raise SystemExit("Check cancelled.") from None
        if not credential:
            raise SystemExit("Check cancelled. No value entered.")
    if not credential:
        raise SystemExit(
            "Set CANVAS_CALENDAR_URL or CANVAS_TOKEN privately in .env. Use --demo for an offline preview."
        )
    if calendar_mode:
        calendar_url = credential
        token = None
        try:
            private_url(base, calendar_url)
        except CanvasError as exc:
            raise SystemExit(str(exc)) from None
    else:
        token = credential
    if checking:
        try:
            asyncio.run(check(base, token, calendar_url))
        except CanvasError as exc:
            raise SystemExit(str(exc)) from None
        except (aiohttp.ClientError, TimeoutError, ValueError, KeyError, OSError):
            raise SystemExit(
                "Canvas connection or response failed. Check the school address, connectivity and permissions."
            ) from None
        return
    from .bot import Caspi

    discord_token = os.getenv("DISCORD_TOKEN")
    if not discord_token:
        raise SystemExit("Set DISCORD_TOKEN privately in .env.")
    owner = numeric("DISCORD_OWNER_ID")
    if not owner:
        raise SystemExit("Set DISCORD_OWNER_ID to your Discord user ID.")
    storage = Storage(os.getenv("DATA_DIR") or "data", owner, base)
    logging.basicConfig(level=logging.INFO)
    logging.getLogger("discord").setLevel(logging.ERROR)
    client = Caspi(
        owner, storage, base, token, numeric("DISCORD_GUILD_ID", "0"), calendar_url=calendar_url
    )
    try:
        client.run(discord_token, log_handler=None)
    except discord.LoginFailure:
        raise SystemExit("Discord login failed. Check DISCORD_TOKEN.") from None


if __name__ == "__main__":
    main()
