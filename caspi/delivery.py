"""Private Discord channel creation and delivery."""

import discord

ROUTES = ("dashboard", "announcements", "reminders", "course-updates")


def private(channel, owner):
    # Unknown members can appear as Objects when member caching is off.
    guild = channel.guild
    perms = {key.id: value.view_channel for key, value in channel.overwrites.items()}
    return (
        perms.get(guild.id) is False
        and (owner == guild.owner_id or perms.get(owner) is True)
        and all(uid in (owner, guild.me.id) for uid, allow in perms.items() if allow)
    )


def other_admins(guild, owner):
    # Avoid relying on a partially cached member list.
    return guild.owner_id != owner or any(role.permissions.administrator for role in guild.roles)


def validate(channel, owner):
    if not private(channel, owner):
        raise ValueError(
            "Require private channels with View Channel denied for @everyone and granted only to you and Caspi. Check /setup."
        )
    permissions = channel.permissions_for(channel.guild.me)
    if not (permissions.view_channel and permissions.send_messages and permissions.embed_links):
        raise ValueError(
            "Caspi needs View Channel, Send Messages and Embed Links in each selected channel."
        )


async def configure(guild, owner, state, selected, share, save):
    if state.guild and state.guild != guild.id:
        raise ValueError("This installation is already bound to a different server.")
    if selected:
        if set(selected) != set(ROUTES) or len({ch.id for ch in selected.values()}) != 4:
            raise ValueError("Choose four distinct private text channels or leave all four blank.")
        for channel in selected.values():
            if channel.guild.id != guild.id:
                raise ValueError("Select channels in this server.")
            validate(channel, owner.id)
        state.channels = {route: ch.id for route, ch in selected.items()}
    else:
        overwrites = {
            guild.default_role: discord.PermissionOverwrite(view_channel=False),
            owner: discord.PermissionOverwrite(view_channel=True, read_message_history=True),
            guild.me: discord.PermissionOverwrite(
                view_channel=True, send_messages=True, embed_links=True, read_message_history=True
            ),
        }
        category = guild.get_channel(state.category)
        for route in ROUTES:
            channel = guild.get_channel(state.channels.get(route))
            if channel:
                validate(channel, owner.id)
                continue
            if not guild.me.guild_permissions.manage_channels:
                raise ValueError(
                    "Grant Manage Channels for automatic setup or supply four existing private channels."
                )
            if not category:
                category = await guild.create_category(
                    "Caspi", overwrites=overwrites, reason="Caspi setup"
                )
                state.guild = guild.id
                state.category = category.id
                save()
            channel = await guild.create_text_channel(
                route, category=category, overwrites=overwrites, reason="Caspi setup"
            )
            state.channels[route] = channel.id
            save()
            validate(channel, owner.id)
    state.share = share
    state.guild = guild.id
    save()


def card(title, body, color=0x507ACE):
    embed = discord.Embed(title=title[:240], description=body[:4000], color=color)
    embed.set_footer(text="Caspi  •  Asia/Manila  /  /status")
    return embed


class Delivery:
    def __init__(self, client, owner, state):
        self.client, self.owner, self.state = client, owner, state
        self.last_page = None

    async def destination(self, route):
        guild = self.client.get_guild(self.state.guild)
        if route != "dm" and guild and (self.state.share or not other_admins(guild, self.owner)):
            channel = guild.get_channel(self.state.channels.get(route))
            if channel:
                try:
                    validate(channel, self.owner)
                except ValueError:
                    pass
                else:
                    return channel
        user = self.client.get_user(self.owner) or await self.client.fetch_user(self.owner)
        return await user.create_dm()

    async def publish(self, message):
        channel = await self.destination(message.route)
        ping = message.ping and not message.silent
        allowed = discord.AllowedMentions(
            everyone=False,
            roles=False,
            users=[discord.Object(id=self.owner)] if ping else False,
            replied_user=False,
        )
        color = 0xD76445 if ping else 0x46776B if message.route == "course-updates" else 0x507ACE
        await channel.send(
            content=f"<@{self.owner}>" if ping else None,
            embed=card(message.title, message.body, color),
            silent=message.silent,
            allowed_mentions=allowed,
        )

    async def update(self, page):
        channel = await self.destination("dashboard")
        state = self.state
        if state.dashboard_id and channel.id != state.dashboard_channel:
            old = self.client.get_channel(state.dashboard_channel)
            if old:
                try:
                    await old.get_partial_message(state.dashboard_id).edit(
                        embed=card("Dashboard moved", "Use /dashboard for your current view.")
                    )
                except discord.HTTPException:
                    pass
            state.dashboard_id = 0
        embed = card("Coursework  ·  This week", page, 0x46776B)
        if state.dashboard_id and self.last_page == page:
            return
        if state.dashboard_id:
            try:
                await channel.get_partial_message(state.dashboard_id).edit(
                    embed=embed, allowed_mentions=discord.AllowedMentions.none()
                )
                self.last_page = page
                return
            except discord.NotFound:
                state.dashboard_id = 0
        posted = await channel.send(
            embed=embed, silent=True, allowed_mentions=discord.AllowedMentions.none()
        )
        state.dashboard_id = posted.id
        state.dashboard_channel = channel.id
        self.last_page = page
