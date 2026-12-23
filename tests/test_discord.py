from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase

import discord

from caspi.core import State
from caspi.delivery import ROUTES, configure, private


class Member(discord.Object):
    pass


class School:
    id = 33
    owner_id = 1
    default_role = discord.Object(id=33)
    me = Member(2)
    me.guild_permissions = discord.Permissions(manage_channels=True)

    def __init__(self):
        self.roles = []
        self.channels = {}

    def get_channel(self, ident):
        return self.channels.get(ident)

    async def create_category(self, name, **kwargs):
        return self.create(name, **kwargs)

    async def create_text_channel(self, name, **kwargs):
        return self.create(name, **kwargs)

    def create(self, name, overwrites, **kwargs):
        channel = SimpleNamespace(
            id=len(self.channels) + 10,
            name=name,
            guild=self,
            overwrites=overwrites,
            permissions_for=lambda member: discord.Permissions(
                view_channel=True, send_messages=True, embed_links=True
            ),
        )
        self.channels[channel.id] = channel
        return channel


class Setup(IsolatedAsyncioTestCase):
    async def test_privacy_at_creation_and_repeated_setup_reuses_rooms(self):
        guild = School()
        state = State()
        await configure(guild, Member(1), state, {}, False, lambda: None)
        self.assertEqual(set(state.channels), set(ROUTES))
        self.assertTrue(all(private(c, 1) for c in guild.channels.values()))
        await configure(guild, Member(1), state, {}, False, lambda: None)
        self.assertEqual(len(guild.channels), 5)
        channel = guild.get_channel(state.channels["reminders"])
        channel.overwrites[Member(100)] = discord.PermissionOverwrite(view_channel=True)
        self.assertFalse(private(channel, 1))
        with self.assertRaises(ValueError):
            await configure(guild, Member(1), state, {}, True, lambda: None)

    async def test_private_fallback_and_mention_restrictions(self):
        from unittest.mock import AsyncMock

        from caspi.core import Notice
        from caspi.delivery import Delivery

        guild = School()
        state = State()
        owner = Member(1)
        await configure(guild, owner, state, {}, False, lambda: None)
        dm = SimpleNamespace(id=900, send=AsyncMock())
        owner.create_dm = AsyncMock(return_value=dm)
        client = SimpleNamespace(get_guild=lambda _: guild, get_user=lambda _: owner)
        output = Delivery(client, 1, state)
        route = guild.get_channel(state.channels["reminders"])
        route.send = AsyncMock()
        await output.publish(Notice("1", "Recap", "@everyone", silent=True))
        self.assertTrue(route.send.call_args.kwargs["silent"])
        self.assertFalse(route.send.call_args.kwargs["allowed_mentions"].everyone)
        guild.roles = [SimpleNamespace(permissions=discord.Permissions(administrator=True))]
        await output.publish(Notice("2", "Due", "private details", ping=True))
        self.assertEqual(dm.send.call_args.kwargs["content"], "<@1>")
        state.share = True
        route.overwrites[Member(3)] = discord.PermissionOverwrite(view_channel=True)
        await output.publish(Notice("3", "Due", "private details"))
        self.assertEqual(dm.send.await_count, 2)
        self.assertEqual(route.send.await_count, 1)

    async def test_slash_commands_and_owner_boundary_offline(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import AsyncMock

        from caspi.bot import Caspi
        from caspi.core import Storage

        with TemporaryDirectory() as root:
            client = Caspi(
                1,
                Storage(root, 1, "https://dlsu.instructure.com"),
                "https://dlsu.instructure.com",
                "example",
            )
            async with client:
                commands = {
                    cmd.name: cmd.to_dict(client.tree) for cmd in client.tree.get_commands()
                }
                for name in (
                    "setup",
                    "today",
                    "week",
                    "settings",
                    "courses",
                    "status",
                    "pause",
                    "resume",
                    "quiet",
                    "work",
                    "overdue",
                    "recent",
                    "sync",
                    "dashboard",
                ):
                    self.assertIn(name, commands)
                unauthorized = SimpleNamespace(
                    user=Member(3),
                    guild_id=33,
                    response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
                )
                self.assertFalse(await client.tree.interaction_check(unauthorized))
                self.assertTrue(unauthorized.response.send_message.call_args.kwargs["ephemeral"])
                self.assertFalse(client.intents.message_content)

    async def test_calendar_coverage_and_history_stay_private_and_work_prioritizes_upcoming(self):
        from tempfile import TemporaryDirectory
        from unittest.mock import AsyncMock, patch

        from caspi.bot import Caspi
        from caspi.core import Storage
        from tests.test_flow import at, project

        base = "https://canvas.example.org"
        with TemporaryDirectory() as root, patch("caspi.bot.now", return_value=at(20)):
            client = Caspi(
                1,
                Storage(root, 1, base),
                base,
                None,
                calendar_url=base + "/feeds/calendars/user_private.ics",
            )
            async with client:
                interaction = SimpleNamespace(
                    user=Member(1),
                    response=SimpleNamespace(is_done=lambda: False, send_message=AsyncMock()),
                )
                state = client.state
                state.student, state.checked = -1, at(20)
                state.courses = {"23": "Class"}
                state.calendar_entries = 12
                for day in list(range(1, 11)) + [21]:
                    task = project(id=day, name=f"Lab {day}")
                    task.due, task.close, task.status = at(day), None, "unknown"
                    state.tasks[task.key] = task
                await client.tree.get_command("status").callback(interaction)
                sent = interaction.response.send_message
                self.assertTrue(sent.call_args.kwargs["ephemeral"])
                self.assertIn("12 calendar entries · 11 dated requirements", sent.call_args.args[0])
                await client.tree.get_command("overdue").callback(interaction, page=2)
                self.assertTrue(sent.call_args.kwargs["ephemeral"])
                self.assertIn("Page 2 of 2", sent.call_args.kwargs["embed"].description)
                self.assertEqual(
                    [t.name for t in state.work_items(at(20))[:3]],
                    ["Lab 21", "Lab 10", "Lab 9"],
                )
