"""Single-student Discord gateway client. No message reading or public commands."""

import asyncio
import logging
import time
from datetime import datetime
from typing import Literal

import aiohttp
import discord
from discord import app_commands as app

from .calendar_feed import CalendarFeed
from .canvas import Canvas
from .core import MANILA, Notice, dashboard, detail
from .delivery import ROUTES, Delivery, card, configure, other_admins
from .health import heartbeat
from .service import Monitor, calendar_coverage, feed_line, status

logger = logging.getLogger(__name__)

DAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")


def now():
    return int(time.time())


async def reply(i, text):
    send = i.followup.send if i.response.is_done() else i.response.send_message
    await send(text[:1950], ephemeral=True, allowed_mentions=discord.AllowedMentions.none())


class PrivateTree(app.CommandTree):
    async def interaction_check(self, interaction):
        guild = self.client.state.guild or self.client.server
        if interaction.user.id != self.client.owner or (
            guild and interaction.guild_id not in (guild, None)
        ):
            await reply(interaction, "This Caspi installation is private.")
            return False
        return True

    async def on_error(self, interaction, error):
        cause = getattr(error, "original", error)
        logger.warning("Command error (%s)", type(cause).__name__)
        await reply(
            interaction,
            str(cause)
            if isinstance(cause, ValueError)
            else "Couldn't complete that request. Check /status and Caspi’s permissions.",
        )


class Caspi(discord.Client):
    def __init__(self, owner, db, base, token, server=0, *, calendar_url=None):
        super().__init__(
            intents=discord.Intents(guilds=True), allowed_mentions=discord.AllowedMentions.none()
        )
        self.owner, self.server = owner, server
        self.db, self.state = db, db.load()
        if server and self.state.guild and server != self.state.guild:
            raise ValueError("Configured server differs from saved server.")
        self.lock = asyncio.Lock()
        self.base, self.token = base, token
        self.calendar_url = calendar_url
        self.output = Delivery(self, owner, self.state)
        self.tree = PrivateTree(self)
        self.session = self.worker = None
        self.monitor = None
        register(self)

    def save(self):
        self.db.save(self.state)

    async def setup_hook(self):
        self.session = aiohttp.ClientSession(timeout=aiohttp.ClientTimeout(total=25))
        if self.calendar_url:
            source = CalendarFeed(self.session, self.base, self.calendar_url)
        else:
            source = Canvas(self.session, self.base, self.token)
        self.monitor = Monitor(self.state, source, self.output, self.save)
        guild = discord.Object(self.server) if self.server else None
        if guild:
            self.tree.copy_global_to(guild=guild)
        await self.tree.sync(guild=guild)
        self.worker = asyncio.create_task(self.poll())

    async def close(self):
        if self.worker:
            self.worker.cancel()
            await asyncio.gather(self.worker, return_exceptions=True)
        if self.session:
            await self.session.close()
        await super().close()

    async def on_ready(self):
        logger.info("Caspi online. Use /setup in your server.")

    def configured(self):
        return all(route in self.state.channels for route in ROUTES)

    async def poll(self):
        last_try = 0
        while not self.is_closed():
            await self.wait_until_ready()
            async with self.lock:
                clock = now()
                mode = self.state.mode(clock)
                changed = mode != self.state.last_mode
                interval = 120 if not self.state.error else 300
                if self.configured() and (
                    changed or (mode != "paused" and clock - last_try >= interval)
                ):
                    last_try = clock
                    try:
                        await self.monitor.tick(clock)
                    except Exception as error:  # noqa: BLE001 - keep the background monitor alive and report failures without credentials
                        logger.error("Dashboard delivery failed (%s)", type(error).__name__)
                        self.state.delivery_error = (
                            "Dashboard unavailable. Check bot permissions and /setup."
                        )
                        try:
                            await self.monitor.once(
                                Notice(
                                    f"delivery:{clock // 3600}",
                                    "Caspi needs attention",
                                    self.state.delivery_error,
                                    "dm",
                                ),
                                clock,
                            )
                        except Exception as failure:  # noqa: BLE001 - isolate failures in the alert path
                            logger.error("Could not persist warning (%s)", type(failure).__name__)
                ok = mode == "paused" or not (self.state.error or self.state.delivery_error)
                try:
                    heartbeat(self.db.path.parent, now(), ok and self.is_ready())
                except OSError:
                    logger.error("Cannot write health file.")
            await asyncio.sleep(15)

    async def changed(self):
        self.save()
        if self.configured():
            await self.monitor.refresh(now())


class Setup(discord.ui.View):
    def __init__(self, client, channels, share):
        super().__init__(timeout=180)
        self.client, self.channels, self.share = client, channels, share
        if channels:
            self.confirm.label = "Use selected channels"
        elif client.configured():
            self.confirm.label = "Reconfigure channels"
        self.finished = False

    async def interaction_check(self, i):
        return i.user.id == self.client.owner and i.guild is not None and not self.finished

    @discord.ui.button(label="Create four channels", style=discord.ButtonStyle.primary)
    async def confirm(self, i: discord.Interaction, button: discord.ui.Button):
        self.finished = True
        await i.response.defer()
        client = self.client
        try:
            async with client.lock:
                await configure(
                    i.guild, i.user, client.state, self.channels, self.share, client.save
                )
                await i.edit_original_response(
                    content="Channels ready. Checking Canvas…", view=None, embed=None
                )
                await client.monitor.tick(now())
            await i.edit_original_response(
                content="Setup complete. Use /courses and /settings to customize Caspi.\n"
                + status(client.state, now())
            )
        except (ValueError, discord.HTTPException) as exc:
            text = (
                str(exc)
                if isinstance(exc, ValueError)
                else "Check channel permissions and DMs, then retry /setup. Saved channels will be reused."
            )
            await i.edit_original_response(content=text, view=None, embed=None)
        finally:
            self.stop()

    @discord.ui.button(label="Cancel")
    async def cancel(self, i: discord.Interaction, button: discord.ui.Button):
        self.finished = True
        await i.response.edit_message(content="Setup cancelled.", embed=None, view=None)
        self.stop()


def register(client):
    tree, s = client.tree, client.state

    @tree.command(
        description="Preview Caspi channels. Supply all four existing channels, or leave them blank."
    )
    @app.guild_only()
    @app.describe(
        allow_admins="Explicitly allow coursework in restricted channels visible to other server admins."
    )
    async def setup(
        i: discord.Interaction,
        dashboard_channel: discord.TextChannel = None,
        announcements: discord.TextChannel = None,
        reminders: discord.TextChannel = None,
        updates: discord.TextChannel = None,
        allow_admins: bool = False,
    ):
        rooms = (dashboard_channel, announcements, reminders, updates)
        if any(rooms) and not all(rooms):
            return await reply(i, "Select all four private text channels, or leave all four blank.")
        chosen = dict(zip(ROUTES, rooms)) if all(rooms) else {}
        risk = other_admins(i.guild, client.owner)
        destination = (
            "DMs for all updates"
            if risk and not allow_admins
            else "Restricted channels for coursework"
        )
        plan = []
        for route in ROUTES:
            channel = chosen.get(route) or i.guild.get_channel(s.channels.get(route))
            plan.append(
                f"**{route}**  ·  " + (channel.mention if channel else "Create private channel")
            )
        audience = "The server owner and Administrator roles can see private channels."
        plan.extend(
            [
                "",
                audience,
                f"**Delivery**  ·  {destination}",
                "Calendar only · Dated coursework and reminders. Check submissions manually in Canvas."
                if client.calendar_url
                else "Inbox and discussion alerts always go to DMs. Canvas credentials stay on the host.",
                "Run /setup with four channels to reuse them. Unselected channels stay untouched.",
            ]
        )
        await i.response.send_message(
            embed=card("Set up Caspi", "\n".join(plan)),
            view=Setup(client, chosen, allow_admins),
            ephemeral=True,
        )

    async def show(i, view, *, page=1):
        if not s.checked:
            return await reply(i, "No successful Canvas check yet. Use /setup or /status.")
        title = "Past dates" if client.calendar_url and view == "overdue" else view.title()
        clock = now()
        text = status(s, clock) + "\n\n" + dashboard(s, clock, view, page=page)
        await i.response.send_message(embed=card("Caspi  ·  " + title, text), ephemeral=True)

    @tree.command(name="dashboard", description="Show your current dashboard privately")
    async def dashboard_command(i: discord.Interaction):
        await show(i, "dashboard")

    @tree.command(description="See today’s requirements and outstanding late work")
    async def today(i: discord.Interaction):
        await show(i, "today")

    @tree.command(description="Check the next seven days")
    async def week(i: discord.Interaction):
        await show(i, "week")

    @tree.command(description="Review past calendar dates or overdue and closed work")
    @app.describe(page="Page of results, starting at 1")
    async def overdue(i: discord.Interaction, page: app.Range[int, 1] = 1):
        await show(i, "overdue", page=page)

    @tree.command(description="See recently changed course materials and announcements")
    async def recent(i: discord.Interaction):
        if client.calendar_url:
            return await reply(
                i,
                "The calendar feed excludes announcements and course materials. Use /week for dated coursework.",
            )
        items = [item for item in s.feed.values() if item["kind"] not in ("Discussion", "Inbox")]
        items.sort(key=lambda t: t.get("version") or "", reverse=True)
        await i.response.send_message(
            embed=card(
                "Recent course activity",
                "\n".join(feed_line(s, t) for t in items[:12]) or "Nothing yet.",
            ),
            ephemeral=True,
        )

    @tree.command(
        name="status", description="Check Canvas connectivity, data freshness and operating mode"
    )
    async def health(i: discord.Interaction):
        details = [status(s, now()), s.delivery_error]
        if s.calendar_only:
            details.append(calendar_coverage(s))
        if not client.configured():
            details.append("Finish /setup in your server.")
        if s.restricted:
            details.append("Restricted feeds · " + ", ".join(s.restricted)[:1000])
        if s.override and s.until > now():
            details.append(f"Temporary mode ends <t:{s.until}:F>")
        if s.weekly:
            details.append(
                "Weekly · " + ", ".join(f"{DAYS[int(k)]} {v}" for k, v in sorted(s.weekly.items()))
            )
        await reply(i, "\n".join(filter(bool, details)))

    @tree.command(description="Check Canvas now and update the dashboard")
    async def sync(i: discord.Interaction):
        if not client.configured():
            return await reply(i, "Run /setup first.")
        if s.mode(now()) == "paused":
            return await reply(i, "Paused. Use /resume to restart checks.")
        await i.response.defer(ephemeral=True)
        async with client.lock:
            await client.monitor.tick(now())
        await reply(i, status(s, now()))

    @tree.command(description="View or change recap hours and overdue reminders")
    @app.describe(hours="Comma-separated local hours, 0–23. Example 0,3,6,9,12,15,18,21")
    async def settings(
        i: discord.Interaction, overdue_reminders: bool | None = None, hours: str | None = None
    ):
        chosen = None
        if hours:
            try:
                chosen = sorted(set(map(int, hours.split(","))))
            except ValueError:
                return await reply(i, "Enter hours as whole numbers separated by commas.")
            if not chosen or min(chosen) < 0 or max(chosen) > 23:
                return await reply(i, "Choose hours from 0 to 23.")
        async with client.lock:
            if chosen:
                s.hours = chosen
            if overdue_reminders is not None:
                s.overdue = overdue_reminders
            client.save()
        await reply(
            i,
            "Manila recaps · "
            + ", ".join(f"{h:02}:00" for h in s.hours)
            + "\n03:00 is always silent when enabled.\nOverdue reminders · "
            + ("On" if s.overdue else "Off"),
        )

    @tree.command(
        description="List active subjects or mute one subject without hiding its coursework"
    )
    async def courses(i: discord.Interaction, course: str | None = None, mute: bool | None = None):
        if mute is not None:
            if course not in s.courses:
                return await reply(i, "Select a course in the course option.")
            await i.response.defer(ephemeral=True)
            async with client.lock:
                s.muted[course] = mute
                await client.changed()
        await reply(
            i,
            "\n".join(
                f"**{name}** · {'Muted, including urgent alerts' if s.muted.get(cid) else 'Monitoring'}"
                for cid, name in s.courses.items()
            )
            or "No courses yet. Check /status.",
        )

    @courses.autocomplete("course")
    async def course_choices(i: discord.Interaction, current: str):
        if i.user.id != client.owner:
            return []
        return [
            app.Choice(name=name[:100], value=cid)
            for cid, name in s.courses.items()
            if current.lower() in name.lower()
        ][:25]

    @tree.command(
        description="Find coursework and manage reminders or mark external work completed locally"
    )
    async def work(
        i: discord.Interaction,
        assignment: str,
        action: Literal["view", "snooze", "mute", "done", "restore"] = "view",
        minutes: app.Range[int, 1, 43200] = 60,
    ):
        if assignment not in s.tasks:
            return await reply(i, "Choose a listed assignment.")
        await i.response.defer(ephemeral=True)
        async with client.lock:
            if action != "view":
                s.act(assignment, action, now(), minutes)
                await client.changed()
            text = detail(s, s.tasks[assignment], now())
        if action == "snooze":
            text += f"\nSnoozed for {minutes} minutes."
        await reply(i, text)

    @work.autocomplete("assignment")
    async def work_choices(i: discord.Interaction, current: str):
        if i.user.id != client.owner:
            return []
        options = []
        for t in s.work_items(now()):
            name = f"{s.courses[t.course]} · {t.name}"
            if current.lower() in name.lower():
                options.append(app.Choice(name=name[:100], value=t.key))
        return options[:25]

    async def change_mode(i, mode, minutes=0, days=None, until=None):
        if sum(bool(x) for x in (days, minutes, until)) > 1:
            return await reply(i, "Choose a duration, an end time or recurring weekdays.")
        clock = now()
        if until:
            try:
                end = datetime.strptime(until, "%Y-%m-%d %H:%M").replace(tzinfo=MANILA)
            except ValueError:
                return await reply(i, "Use YYYY-MM-DD HH:MM in Manila time.")
            if end.timestamp() <= clock:
                return await reply(i, "Pick a future time.")
            minutes = (end.timestamp() - clock) / 60
        weekly = []
        if days:
            try:
                weekly = [DAYS.index(x.strip().lower()[:3]) for x in days.split(",")]
            except ValueError:
                return await reply(i, "Use weekdays such as Sat,Sun.")
        await i.response.defer(ephemeral=True)
        async with client.lock:
            s.set_mode(mode, clock, minutes=minutes, days=weekly)
            client.save()
            if client.configured():
                if s.mode(clock) != s.last_mode:
                    await client.monitor.tick(clock)
                else:
                    await client.changed()
        await reply(i, ("Updated weekly schedule.\n" if weekly else "") + status(s, now()))

    @tree.command(
        description="Keep only urgent reminders and the dashboard. Optional duration or weekdays."
    )
    @app.describe(days="Weekly, e.g. Sat,Sun", until="Manila date and time, YYYY-MM-DD HH:MM")
    async def quiet(
        i: discord.Interaction,
        minutes: app.Range[int, 1, 525600] = None,
        days: str | None = None,
        until: str | None = None,
    ):
        await change_mode(i, "quiet", minutes, days, until)

    @tree.command(description="Suspend Canvas checks and alerts. Optional duration or weekdays.")
    @app.describe(days="Weekly, e.g. Sat,Sun", until="Manila date and time, YYYY-MM-DD HH:MM")
    async def pause(
        i: discord.Interaction,
        minutes: app.Range[int, 1, 525600] = None,
        days: str | None = None,
        until: str | None = None,
    ):
        await change_mode(i, "paused", minutes, days, until)

    @tree.command(description="Return to active now, or clear breaks for selected weekdays")
    async def resume(i: discord.Interaction, days: str | None = None):
        await change_mode(i, "active", days=days)
