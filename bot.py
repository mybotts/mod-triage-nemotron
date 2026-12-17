"""Discord moderation triage bot wrapper.

Each guild message is sent to triage.decide_message, which asks NVIDIA
Nemotron 3.5 Decision on GMI Cloud for action and category probabilities.
High confidence removals are deleted and logged. Everything uncertain is
sent to the mod log channel for a human decision.

Environment variables:
    DISCORD_TOKEN            Bot token from the Discord developer portal.
    MOD_LOG_CHANNEL_ID       Channel id where moderation embeds are posted.
    AUTO_REMOVE_THRESHOLD    Optional, default 0.90. Documented for the
                             operator; the auto decision itself comes from
                             triage.decide_message.
    DEBUG_REACT              Optional. Set to 1 to react to allowed messages.

Usage:
    python3 bot.py              Run the bot.
    python3 bot.py --selftest   Run three sample decisions, no Discord login.
"""

import argparse
import asyncio
import functools
import json
import os
import re
import sys
from datetime import datetime, timezone

try:
    import discord
except ImportError:
    discord = None

try:
    from triage import decide_message
except ImportError:
    decide_message = None

LINK_RE = re.compile(r"https?://", re.IGNORECASE)


def require_decide_message():
    if decide_message is None:
        raise RuntimeError(
            "triage.py is missing or failed to import. "
            "Place triage.py next to bot.py before running."
        )
    return decide_message


def truncate(text, limit=500):
    if len(text) <= limit:
        return text
    return text[: limit - 3] + "..."


def build_embed(message, result, title):
    embed = discord.Embed(title=title, color=discord.Color.orange())
    embed.add_field(name="Author", value=f"{message.author} ({message.author.id})", inline=False)
    embed.add_field(name="Channel", value=f"#{message.channel.name}", inline=True)
    embed.add_field(name="Action", value=str(result.get("action", "unknown")), inline=True)
    embed.add_field(
        name="Action probability",
        value=f"{float(result.get('action_probability', 0)):.3f}",
        inline=True,
    )
    embed.add_field(name="Category", value=str(result.get("category", "unknown")), inline=True)
    embed.add_field(
        name="Category probability",
        value=f"{float(result.get('category_probability', 0)):.3f}",
        inline=True,
    )
    embed.add_field(
        name="Needs human probability",
        value=f"{float(result.get('needs_human_probability', 0)):.3f}",
        inline=True,
    )
    embed.add_field(name="Urgency", value=str(result.get("urgency_level", "unknown")), inline=True)
    embed.add_field(
        name="Urgency probability",
        value=f"{float(result.get('urgency_probability', 0)):.3f}",
        inline=True,
    )
    embed.add_field(name="Auto", value=str(bool(result.get("auto", False))), inline=True)
    embed.add_field(name="Latency", value=f"{result.get('latency_ms', 'unknown')} ms", inline=True)
    embed.add_field(name="Message", value=truncate(message.content or "(no text)"), inline=False)
    return embed


class TriageBot(discord.Client if discord is not None else object):
    def __init__(self, mod_log_channel_id, auto_remove_threshold, debug_react=False):
        if discord is None:
            raise RuntimeError("discord.py is not installed. Run: pip install discord.py")
        intents = discord.Intents.default()
        intents.message_content = True
        intents.members = True
        super().__init__(intents=intents)
        self.mod_log_channel_id = mod_log_channel_id
        self.auto_remove_threshold = auto_remove_threshold
        self.debug_react = debug_react

    async def get_mod_log_channel(self):
        channel = self.get_channel(self.mod_log_channel_id)
        if channel is None:
            channel = await self.fetch_channel(self.mod_log_channel_id)
        return channel

    async def on_ready(self):
        print(f"Logged in as {self.user} (id {self.user.id})")

    async def on_message(self, message):
        if message.author.bot:
            return
        if message.guild is None:
            return
        if not message.content:
            return

        now = datetime.now(timezone.utc)
        author_age_days = max(0, (now - message.author.created_at).days)
        has_link = bool(LINK_RE.search(message.content))
        mentions_everyone = bool(message.mention_everyone)

        decide = require_decide_message()
        loop = asyncio.get_running_loop()
        result = await loop.run_in_executor(
            None,
            functools.partial(
                decide,
                message.content,
                message.channel.name,
                author_age_days,
                has_link,
                mentions_everyone,
            ),
        )

        action = result.get("action")
        auto = bool(result.get("auto", False))

        if auto and action == "remove":
            try:
                await message.delete()
            except (discord.Forbidden, discord.NotFound) as exc:
                print(f"Could not delete message {message.id}: {exc}", file=sys.stderr)
            channel = await self.get_mod_log_channel()
            await channel.send(embed=build_embed(message, result, "Auto removed message"))
            return

        if auto and action == "allow":
            if self.debug_react:
                try:
                    await message.add_reaction("\u2705")
                except discord.HTTPException:
                    pass
            return

        # Flag, escalate, or low confidence: a human decides, nothing deleted.
        title = f"Needs review: {action or 'unknown'}"
        channel = await self.get_mod_log_channel()
        await channel.send(embed=build_embed(message, result, title))


def run_selftest():
    decide = require_decide_message()
    samples = [
        ("gm frens, how do i stake my tokens for guild rewards?", "support", 400, False, False),
        ("@everyone claim your free mint here http://claim-avocado-drop.xyz", "announcements", 1, True, True),
        ("you are pathetic, nobody wants you in this guild, leave", "general", 120, False, False),
    ]
    for text, channel, age, has_link, mentions in samples:
        result = decide(text, channel, age, has_link, mentions)
        print(text)
        print(json.dumps(result, indent=2, default=str))
        print()


def main():
    parser = argparse.ArgumentParser(description="Discord moderation triage bot")
    parser.add_argument(
        "--selftest",
        action="store_true",
        help="Run decide_message on three sample messages and exit",
    )
    args = parser.parse_args()

    if args.selftest:
        run_selftest()
        return

    if discord is None:
        print("discord.py is not installed. Run: pip install discord.py", file=sys.stderr)
        raise SystemExit(1)

    token = os.environ.get("DISCORD_TOKEN")
    if not token:
        print("DISCORD_TOKEN environment variable is not set.", file=sys.stderr)
        raise SystemExit(1)

    raw_channel_id = os.environ.get("MOD_LOG_CHANNEL_ID")
    if not raw_channel_id:
        print("MOD_LOG_CHANNEL_ID environment variable is not set.", file=sys.stderr)
        raise SystemExit(1)
    try:
        mod_log_channel_id = int(raw_channel_id)
    except ValueError:
        print("MOD_LOG_CHANNEL_ID must be a numeric channel id.", file=sys.stderr)
        raise SystemExit(1)

    try:
        auto_remove_threshold = float(os.environ.get("AUTO_REMOVE_THRESHOLD", "0.90"))
    except ValueError:
        print("AUTO_REMOVE_THRESHOLD must be a number such as 0.90.", file=sys.stderr)
        raise SystemExit(1)

    debug_react = os.environ.get("DEBUG_REACT", "").strip() in ("1", "true", "yes")

    bot = TriageBot(mod_log_channel_id, auto_remove_threshold, debug_react=debug_react)
    bot.run(token)


if __name__ == "__main__":
    main()
