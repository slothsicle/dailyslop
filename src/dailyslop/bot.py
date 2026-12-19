"""Discord glue: listens for score pastes, reposts them compactly, serves /leaderboard."""

from __future__ import annotations

import asyncio
import logging
import os
from collections.abc import Callable

import discord
from discord import app_commands

from dailyslop.boards import SCOPES, Record, build_board, daily_puzzles, find_records
from dailyslop.db import Database
from dailyslop.games import GAMES, Game
from dailyslop.handler import Handled, handle_message, replace_score
from dailyslop.leaderboard import (
    Entry,
    page_count,
    page_size_for,
    perfect_standing,
    quote_annotation,
    render_page,
)
from dailyslop.permcheck import check_members, check_permissions, render

log = logging.getLogger("dailyslop")

VIEW_TIMEOUT = 600  # seconds before buttons stop working
LEADERBOARD_TTL = 300  # /leaderboard replies delete themselves this many seconds after posting


def board_for(
    db: Database, guild: discord.Guild, game: Game, scope: str, puzzle: int | None = None
) -> tuple[str, list[Entry]]:
    """Build one server's board, using that server's member list and nicknames.
    `puzzle` pins the daily board to one puzzle instead of the latest."""
    members = guild.members  # needs the Server Members intent
    return build_board(
        db,
        guild.id,
        game,
        scope,
        member_ids={m.id for m in members},
        names={m.id: m.display_name for m in members},
        puzzle=puzzle,
    )


def personal_line(record: Record) -> str:
    """A new personal best: one line on the score post itself."""
    when = {
        "all-time": "All-time personal best",
        "monthly": f"Personal best for {record.label}",
        "weekly": "Personal best of the week",
    }[record.scope]
    return f"🎉 {when}! (previous: {record.previous:,})"


def server_line(name: str, game: Game, total: int, record: Record) -> str:
    """A new server best: its own message, pinging whoever held the old best."""
    what = {
        "all-time": f"a new all-time {game.title} server record",
        "monthly": f"the server's best {game.title} score for {record.label}",
        "weekly": f"the server's best {game.title} score of the week",
    }[record.scope]
    text = f"🏆 **{name}** just set {what}: **{total:,}** (previous best {record.previous:,})."
    if record.holders:
        pings = " ".join(f"<@{uid}>" for uid in record.holders)
        text += f" {pings}, you've been knocked off the top."
    return text


def ordinal(n: int) -> str:
    suffix = "th" if 10 <= n % 100 <= 20 else {1: "st", 2: "nd", 3: "rd"}.get(n % 10, "th")
    return f"{n}{suffix}"


def perfect_line(
    name: str, game: Game, total: int, count: int, standing: str, dethroned: tuple[int, ...] = ()
) -> str:
    """A perfect game: its own message, pinging anyone just passed for the most of them."""
    which = "first" if count == 1 else ordinal(count)
    text = (
        f"💯 **{name}** got a perfect {game.title} score of **{total:,}**! "
        f"That's their {which} perfect game. {standing}"
    )
    if dethroned:
        pings = " ".join(f"<@{uid}>" for uid in dethroned)
        text += f" {pings}, you've been knocked off the top."
    return text


def puzzles_for(db: Database, guild: discord.Guild, game: Game) -> list[int]:
    """Puzzles this server has scores for, newest first (for the Earlier/Later day buttons)."""
    return daily_puzzles(db, guild.id, game, {m.id for m in guild.members})


def board_embed(
    title: str, entries: list[Entry], page: int, scope: str, url: str = ""
) -> discord.Embed:
    size = page_size_for(scope)
    embed = discord.Embed(
        title=title, url=url or None, description=render_page(entries, page, size)
    )
    embed.set_footer(text=f"Page {page + 1}/{page_count(entries, size)}")
    return embed


SCOPE_LABELS = {"daily": "Daily", "weekly": "Weekly", "monthly": "Monthly", "all-time": "All-time"}


class PeriodButton(discord.ui.Button["LeaderboardView"]):
    def __init__(self, scope: str) -> None:
        super().__init__(label=SCOPE_LABELS[scope], style=discord.ButtonStyle.secondary, row=0)
        self.scope = scope

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        await self.view.switch(interaction, self.scope)


class DayButton(discord.ui.Button["LeaderboardView"]):
    def __init__(self, step: int) -> None:
        label = "Earlier day" if step > 0 else "Later day"
        super().__init__(label=label, style=discord.ButtonStyle.secondary, row=1)
        self.step = step

    async def callback(self, interaction: discord.Interaction) -> None:
        assert self.view is not None
        await self.view.shift_day(interaction, self.step)


class LeaderboardView(discord.ui.View):
    """A board with period buttons (daily/weekly/...) on top and page buttons below.

    With `puzzles` (newest-first puzzle ids) the Daily board also gets Earlier/Later day buttons."""

    def __init__(
        self,
        build: Callable[[str, int | None], tuple[str, list[Entry]]],
        scope: str = "daily",
        *,
        period_buttons: bool = True,
        url: str = "",
        puzzles: Callable[[], list[int]] | None = None,
    ) -> None:
        super().__init__(timeout=VIEW_TIMEOUT)
        self.build = build  # (scope, puzzle) -> (title, entries), rebuilt fresh on every change
        self.url = url  # the game's website; the embed title links to it
        self.puzzles_fn = puzzles
        self.puzzles: list[int] = []
        self.day = 0  # index into self.puzzles; 0 = the newest
        self.scope = scope
        self.page = 0
        self.message: discord.Message | None = None
        self._rebuild()
        if period_buttons:  # the bot's own auto-posts are always the daily board: no toggle
            for s in SCOPES:
                self.add_item(PeriodButton(s))
        if puzzles is not None:
            self.add_item(DayButton(+1))
            self.add_item(DayButton(-1))
        self._sync_buttons()

    def _rebuild(self) -> None:
        if self.puzzles_fn is not None:
            self.puzzles = self.puzzles_fn()
            self.day = min(self.day, max(len(self.puzzles) - 1, 0))
        puzzle = self.puzzles[self.day] if self.day and self.puzzles else None
        self.title, self.entries = self.build(self.scope, puzzle)

    def _sync_buttons(self) -> None:
        last = page_count(self.entries, page_size_for(self.scope)) - 1
        self.prev_button.disabled = self.page <= 0
        self.next_button.disabled = self.page >= last
        for child in self.children:
            if isinstance(child, PeriodButton):
                child.style = (
                    discord.ButtonStyle.primary
                    if child.scope == self.scope
                    else discord.ButtonStyle.secondary
                )
            elif isinstance(child, DayButton):
                daily = self.scope == "daily"
                at_end = self.day + 1 >= len(self.puzzles) if child.step > 0 else self.day <= 0
                child.disabled = not daily or at_end

    async def _show(self, interaction: discord.Interaction) -> None:
        self._sync_buttons()
        await interaction.response.edit_message(
            embed=board_embed(self.title, self.entries, self.page, self.scope, self.url), view=self
        )

    async def switch(self, interaction: discord.Interaction, scope: str) -> None:
        self.scope = scope
        self.day = 0  # every period starts on the newest puzzle
        self.page = 0
        self._rebuild()
        await self._show(interaction)

    async def shift_day(self, interaction: discord.Interaction, step: int) -> None:
        self.day += step
        self.page = 0
        self._rebuild()
        await self._show(interaction)

    @discord.ui.button(label="◀", style=discord.ButtonStyle.secondary, row=1)
    async def prev_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.page -= 1
        await self._show(interaction)

    @discord.ui.button(label="▶", style=discord.ButtonStyle.secondary, row=1)
    async def next_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.page += 1
        await self._show(interaction)

    async def on_timeout(self) -> None:
        for child in self.children:
            child.disabled = True  # type: ignore[attr-defined]
        if self.message is not None:
            try:
                await self.message.edit(view=self)
            except discord.HTTPException:
                pass


class SharePromptView(discord.ui.View):
    """One-time question: show this person's scores on their other servers too?"""

    def __init__(self, db: Database, user_id: int) -> None:
        super().__init__(timeout=VIEW_TIMEOUT)
        self.db = db
        self.user_id = user_id
        self.message: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This question is for someone else.", ephemeral=True
            )
            return False
        return True

    async def _answer(self, interaction: discord.Interaction, share: bool) -> None:
        self.db.set_sharing(self.user_id, share)
        self.stop()
        text = (
            "✅ Your scores will show on the leaderboards of every server you share with this bot."
            if share
            else "👍 Your scores will stay on the server where you post them."
        )
        await interaction.response.edit_message(
            content=f"{text} Change it any time with `/sharing`.", view=None, delete_after=20
        )

    @discord.ui.button(label="Share across servers", style=discord.ButtonStyle.success)
    async def share_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._answer(interaction, True)

    @discord.ui.button(label="Keep separate", style=discord.ButtonStyle.secondary)
    async def private_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        await self._answer(interaction, False)

    async def on_timeout(self) -> None:
        # Unanswered: stay private, tidy up. They can still use /sharing.
        if self.message is not None:
            try:
                await self.message.delete()
            except discord.HTTPException:
                pass


REPLACE_TIMEOUT = 60  # seconds to answer "replace the old score?" before we give up


class ReplacePromptView(discord.ui.View):
    """Asked when someone pastes a score for a puzzle they already posted. Only they can answer.

    Replace: store the new score(s) and post them. Keep old, or no answer in time: nothing
    changes. Either way the pasted message goes away (if it was kept for this question) and
    so does this prompt.
    """

    def __init__(
        self,
        bot: DailySlopBot,
        message: discord.Message,
        shares: list[Handled],
        *,
        keep_original: bool,
        quote: str,
    ) -> None:
        super().__init__(timeout=REPLACE_TIMEOUT)
        self.bot = bot
        self.user_id = message.author.id
        self.name = message.author.display_name
        self.channel = message.channel
        self.guild = message.guild
        self.shares = shares
        self.quote = quote
        # The paste stays in the channel until answered only if nothing else of it was posted.
        self.original: discord.Message | None = message if keep_original else None
        self.prompt: discord.Message | None = None

    async def interaction_check(self, interaction: discord.Interaction) -> bool:
        if interaction.user.id != self.user_id:
            await interaction.response.send_message(
                "This question is for someone else.", ephemeral=True
            )
            return False
        return True

    async def _cleanup(self) -> None:
        for msg in (self.prompt, self.original):
            if msg is not None:
                try:
                    await msg.delete()
                except discord.HTTPException:
                    pass

    @discord.ui.button(label="Replace it", style=discord.ButtonStyle.danger)
    async def replace_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.defer()
        assert self.guild is not None
        async with self.bot.channel_lock(self.channel.id):
            quote = self.quote
            for share in self.shares:
                replace_score(
                    self.bot.db,
                    guild_id=self.guild.id,
                    user_id=self.user_id,
                    user_name=self.name,
                    game=share.game,
                    score=share.score,
                )
                await self.bot.post_share(
                    self.channel, self.guild, self.user_id, self.name, share, quote
                )
                quote = ""  # the comment goes on the first one only
        await self._cleanup()

    @discord.ui.button(label="Keep the old one", style=discord.ButtonStyle.secondary)
    async def keep_button(self, interaction: discord.Interaction, _: discord.ui.Button) -> None:
        self.stop()
        await interaction.response.defer()
        await self._cleanup()

    async def on_timeout(self) -> None:
        await self._cleanup()  # no answer = keep the old score; the paste and prompt go


class DailySlopBot(discord.Client):
    def __init__(self, db: Database) -> None:
        intents = discord.Intents.default()
        intents.message_content = True  # privileged: enable it in the Developer Portal
        intents.members = True  # privileged: needed to know who is in each server
        super().__init__(intents=intents)
        self.db = db
        self.tree = app_commands.CommandTree(self)
        self._channel_locks: dict[int, asyncio.Lock] = {}
        self._register_commands()

    def mutual_server_count(self, user_id: int) -> int:
        """How many servers running this bot the user is a member of."""
        return sum(1 for g in self.guilds if g.get_member(user_id) is not None)

    def _register_commands(self) -> None:
        game_choices = [app_commands.Choice(name=g.title, value=g.key) for g in GAMES.values()]

        @self.tree.command(
            name="leaderboard", description="Show a game's leaderboard (switch period with the buttons)"
        )
        @app_commands.guild_only()
        @app_commands.choices(game=game_choices)
        async def leaderboard(
            interaction: discord.Interaction, game: app_commands.Choice[str]
        ) -> None:
            guild, chosen = interaction.guild, GAMES[game.value]
            assert guild is not None  # guild_only
            view = LeaderboardView(
                lambda scope, puzzle: board_for(self.db, guild, chosen, scope, puzzle),
                url=chosen.url,
                puzzles=lambda: puzzles_for(self.db, guild, chosen),
            )
            if not view.entries:
                await interaction.response.send_message(
                    f"No {chosen.title} scores yet.", ephemeral=True
                )
                return
            await interaction.response.send_message(
                embed=board_embed(view.title, view.entries, 0, view.scope, view.url),
                view=view,
                delete_after=LEADERBOARD_TTL,  # the channel stays clean; auto-posts are not affected
            )
            view.message = await interaction.original_response()

        @self.tree.command(
            name="purge",
            description="Delete the bot's old posts in this channel (keeps each game's latest board)",
        )
        @app_commands.guild_only()
        @app_commands.rename(all_posts="all")
        @app_commands.describe(
            limit="How many recent messages to look through (default 200)",
            all_posts="Delete every bot post, including each game's latest board",
        )
        async def purge(
            interaction: discord.Interaction,
            limit: app_commands.Range[int, 1, 1000] = 200,
            all_posts: bool = False,
        ) -> None:
            channel = interaction.channel
            if channel is None or not hasattr(channel, "purge"):
                await interaction.response.send_message(
                    "I can't purge this kind of channel.", ephemeral=True
                )
                return
            await interaction.response.defer(ephemeral=True)
            try:
                async with self.channel_lock(channel.id):
                    keep = set() if all_posts else self.db.latest_post_ids(channel.id)
                    deleted = await channel.purge(  # type: ignore[union-attr]
                        limit=limit,
                        check=lambda m: m.author.id == self.user.id and m.id not in keep,
                    )
                    self.db.forget_posts(channel.id, keep)
            except discord.HTTPException as exc:
                log.warning("Purge failed in #%s: %s", channel, exc)
                await interaction.followup.send(
                    "I couldn't delete messages here. I need Manage Messages and Read Message "
                    "History in this channel.",
                    ephemeral=True,
                )
                return
            await interaction.followup.send(
                f"Deleted {len(deleted)} bot message{'s' if len(deleted) != 1 else ''} "
                f"(looked through the last {limit})."
                + ("" if all_posts else " Each game's latest board was kept."),
                ephemeral=True,
            )

        @self.tree.command(
            name="checkperms", description="Check that the bot is set up correctly in this channel"
        )
        @app_commands.guild_only()
        async def checkperms(interaction: discord.Interaction) -> None:
            await interaction.response.send_message(self.permission_report(interaction), ephemeral=True)

        @self.tree.command(
            name="sharing", description="Choose whether your scores show on your other servers"
        )
        @app_commands.choices(
            setting=[
                app_commands.Choice(name="Share across servers", value="share"),
                app_commands.Choice(name="Keep separate", value="private"),
            ]
        )
        async def sharing(
            interaction: discord.Interaction, setting: app_commands.Choice[str] | None = None
        ) -> None:
            if setting is None:
                current = self.db.get_sharing(interaction.user.id)
                state = {True: "shared across servers", False: "kept separate", None: "kept separate (not set)"}[current]
                await interaction.response.send_message(
                    f"Your scores are currently **{state}**.", ephemeral=True
                )
                return
            self.db.set_sharing(interaction.user.id, setting.value == "share")
            await interaction.response.send_message(
                "✅ Your scores will show on every server you share with this bot."
                if setting.value == "share"
                else "👍 Your scores will show only on the server where you post them.",
                ephemeral=True,
            )

    def permission_report(self, interaction: discord.Interaction) -> str:
        """What the bot can do in the channel the command was run in. A slash command works
        even where the bot can't see the channel, which is exactly what this has to catch."""
        guild = interaction.guild
        me = guild.get_member(self.user.id)
        channel = guild.get_channel_or_thread(interaction.channel_id)
        if me is None:
            return "❌ I can't find myself in this server's member list. Try again in a minute."
        if channel is None:
            return (
                "❌ I can't see this channel at all, so I can't read pastes or post here.\n"
                "↳ Fix: give the bot's role **View Channel** in Channel Settings → Permissions "
                "(check the category's too)."
            )
        findings = check_permissions(
            channel.permissions_for(me),
            me.guild_permissions,
            thread=isinstance(channel, discord.Thread),
            timed_out=me.is_timed_out(),
        )
        findings.append(check_members(len(guild.members), guild.member_count or 0))
        return render(channel.mention, findings)

    async def setup_hook(self) -> None:
        dev_guild = os.environ.get("DEV_GUILD_ID")
        if dev_guild:  # instant command sync for a test server
            guild = discord.Object(id=int(dev_guild))
            self.tree.copy_global_to(guild=guild)
            await self.tree.sync(guild=guild)
        else:
            await self.tree.sync()

    async def on_ready(self) -> None:
        log.info("Logged in as %s", self.user)

    def channel_lock(self, channel_id: int) -> asyncio.Lock:
        """One at a time per channel, so two quick pastes can't each delete the other's post."""
        return self._channel_locks.setdefault(channel_id, asyncio.Lock())

    async def post_share(
        self,
        channel: discord.abc.Messageable,
        guild: discord.Guild,
        user_id: int,
        name: str,
        share: Handled,
        quote: str,
    ) -> None:
        """Post one compact score + board, then delete the bot's previous post for the same
        game and puzzle in this channel. Caller must hold the channel lock.

        A new personal best gets a line on the post; a new server best gets its own message
        (so it outlives the post being replaced) that pings whoever held the old best.
        A perfect game gets its own congratulations instead, which pings only whoever it
        passed for the most perfect games."""
        game = share.game
        records = find_records(
            self.db, guild.id, game, user_id, share.score.puzzle, {m.id for m in guild.members}
        )
        view = LeaderboardView(
            lambda scope, _puzzle: board_for(self.db, guild, game, scope, share.score.puzzle),
            period_buttons=False,
            url=game.url,
        )
        content = f"**{name}** · {share.score.display()}"
        grid = getattr(share.score, "grid", "")  # Wordle/Connections: keep their original grid
        if records.personal:
            content += f"\n{personal_line(records.personal)}"
        if grid:
            content += f"\n{grid}"
        if quote:
            content += f"\n{quote}"
        sent = await channel.send(
            content,
            embed=board_embed(view.title, view.entries, 0, view.scope, view.url),
            view=view,
            allowed_mentions=discord.AllowedMentions.none(),  # a comment must never ping
        )
        view.message = sent
        channel_id = sent.channel.id
        old_id = self.db.swap_post(channel_id, game.key, share.score.puzzle, sent.id)
        if old_id is not None:
            try:
                await sent.channel.get_partial_message(old_id).delete()
            except discord.HTTPException:
                pass  # already gone, or we can't delete it: nothing to do
        if records.server:
            try:
                await channel.send(
                    server_line(name, game, share.score.total, records.server),
                    allowed_mentions=discord.AllowedMentions(  # only the dethroned get pinged
                        everyone=False,
                        roles=False,
                        users=[discord.Object(uid) for uid in records.server.holders],
                    ),
                )
            except discord.HTTPException as exc:  # a congrats must never block the rest
                log.warning("Could not post a record message in #%s: %s", channel, exc)
        if records.perfect_count is not None:
            rivals = [m.display_name for uid in records.rivals if (m := guild.get_member(uid))]
            standing = perfect_standing(records.perfect_count, records.rival_count, rivals)
            try:
                await channel.send(
                    perfect_line(
                        name,
                        game,
                        share.score.total,
                        records.perfect_count,
                        standing,
                        records.dethroned,
                    ),
                    allowed_mentions=discord.AllowedMentions(  # only the dethroned get pinged
                        everyone=False,
                        roles=False,
                        users=[discord.Object(uid) for uid in records.dethroned],
                    ),
                )
            except discord.HTTPException as exc:
                log.warning("Could not post a perfect-game message in #%s: %s", channel, exc)

    async def on_message(self, message: discord.Message) -> None:
        if message.author.bot or message.guild is None:
            return
        async with self.channel_lock(message.channel.id):
            await self._on_message(message)

    async def _on_message(self, message: discord.Message) -> None:
        result = handle_message(
            self.db,
            guild_id=message.guild.id,
            user_id=message.author.id,
            user_name=message.author.display_name,
            text=message.content,
        )
        if result is None:
            return  # not a score we fully understand: leave the message alone

        name = message.author.display_name
        quote = quote_annotation(result.annotation)
        new, same, changed = result.new, result.same, result.changed

        # Post first, delete second: if posting fails the original is still there.
        for share in new:
            await self.post_share(
                message.channel, message.guild, message.author.id, name, share, quote
            )
            quote = ""  # their comment travels with the first new score only

        if same:
            labels = ", ".join(f"{s.game.title} {s.game.puzzle_label(s.score.puzzle)}" for s in same)
            await message.channel.send(
                f"{message.author.mention}, you already posted {labels}.", delete_after=10
            )

        if changed:
            lines = ", ".join(
                f"{s.game.title} {s.game.puzzle_label(s.score.puzzle)} "
                f"({s.previous_total:,} → {s.score.total:,})"
                for s in changed
            )
            keep = result.keep_original  # the prompt deletes the paste once it's answered
            prompt = ReplacePromptView(self, message, changed, keep_original=keep, quote=quote)
            prompt.prompt = await message.channel.send(
                f"{message.author.mention}, you already posted {lines}. Replace the old score?",
                view=prompt,
            )
            if keep:
                await self._maybe_ask_to_share(message)
                return  # the paste is deleted when the question is answered
        elif not new and quote:  # only exact repeats: still keep what they wrote
            await message.channel.send(
                f"**{name}**\n{quote}", allowed_mentions=discord.AllowedMentions.none()
            )

        try:
            await message.delete()
        except discord.Forbidden:
            log.warning("Missing Manage Messages in #%s; could not delete score", message.channel)
        except discord.NotFound:
            pass

        await self._maybe_ask_to_share(message)

    async def _maybe_ask_to_share(self, message: discord.Message) -> None:
        """Ask once, the first time someone who is in 2+ of our servers posts a score."""
        user_id = message.author.id
        if not self.db.needs_share_prompt(user_id) or self.mutual_server_count(user_id) < 2:
            return
        self.db.mark_prompted(user_id)  # ask only once, even if they ignore it
        view = SharePromptView(self.db, user_id)
        view.message = await message.channel.send(
            f"{message.author.mention}, you're in more than one server that uses this bot. "
            "Want your scores to show on the leaderboards of those other servers too? "
            "Only you can answer. Otherwise they stay on the server where you post them. "
            "You can change this any time with `/sharing`.",
            view=view,
        )
