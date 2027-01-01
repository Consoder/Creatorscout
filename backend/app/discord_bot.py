"""Reads messages in the channels listed in DISCORD_CHANNEL_IDS and forwards them for triage.

The bot only reads. It never posts: a team member answers in Discord and records the answer here.
Needs a bot invited by a server admin, with the Message Content intent enabled.
"""
import logging

import discord
import httpx

from .config import get_settings

log = logging.getLogger("creatorscout.discord")


def payload(m) -> dict:
    return {"platform": "discord", "external_id": str(m.id), "handle": m.author.name, "channel": f"#{m.channel}", "body": m.content, "posted_at": m.created_at.isoformat()}


def main():
    s = get_settings()
    channels = {int(x) for x in s.discord_channel_ids.split(",") if x.strip()}
    if not (s.discord_bot_token and s.ingest_token and channels):
        raise SystemExit("Set DISCORD_BOT_TOKEN, DISCORD_CHANNEL_IDS and INGEST_TOKEN first")
    intents = discord.Intents.default()
    intents.message_content = True
    bot = discord.Client(intents=intents)

    @bot.event
    async def on_message(m):
        if m.author.bot or m.channel.id not in channels or not m.content.strip():
            return
        async with httpx.AsyncClient(timeout=60) as c:
            r = await c.post(f"{s.api_url}/api/community/ingest", json={"messages": [payload(m)]}, headers={"X-Ingest-Token": s.ingest_token})
        if r.status_code != 200:
            log.error("Ingest failed for message %s: HTTP %s", m.id, r.status_code)

    bot.run(s.discord_bot_token)


if __name__ == "__main__":
    main()
