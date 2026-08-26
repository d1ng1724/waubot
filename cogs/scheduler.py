import datetime
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

import config
import redis_client

TZ = ZoneInfo(config.TIMEZONE)
ALERT_TIMES = [datetime.time(hour=hour, minute=minute, tzinfo=TZ) for hour, minute in config.ALERT_TIMES]


def _build_embed(guild: discord.Guild, locations: dict[int, str]) -> discord.Embed:
    if not locations:
        description = "아직 위치를 등록한 사람이 없습니다."
    else:
        lines = []
        for user_id, location in locations.items():
            member = guild.get_member(user_id)
            name = member.display_name if member else f"<@{user_id}>"
            lines.append(f"**{name}** - {location}")
        description = "\n".join(lines)

    return discord.Embed(title="📍 현재 위치 알림", description=description)


async def update_alert_message(guild: discord.Guild) -> None:
    """가장 최근에 발송된 알림 메시지가 있으면 현재 위치 목록으로 즉시 수정한다."""
    ref = await redis_client.get_alert_message(guild.id)
    if ref is None:
        return
    channel_id, message_id = ref
    channel = guild.get_channel(channel_id)
    if channel is None:
        return

    try:
        message = await channel.fetch_message(message_id)
    except (discord.NotFound, discord.Forbidden):
        return

    locations = await redis_client.get_all_locations(guild.id)
    embed = _build_embed(guild, locations)
    await message.edit(embed=embed, allowed_mentions=discord.AllowedMentions.none())


class SchedulerCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    async def cog_load(self):
        self.send_locations.start()
        self.reset_locations.start()

    def cog_unload(self):
        self.send_locations.cancel()
        self.reset_locations.cancel()

    @tasks.loop(time=ALERT_TIMES)
    async def send_locations(self):
        for guild in self.bot.guilds:
            channel_id = await redis_client.get_guild_channel(guild.id)
            if channel_id is None:
                continue
            channel = guild.get_channel(channel_id)
            if channel is None:
                continue

            locations = await redis_client.get_all_locations(guild.id)
            embed = _build_embed(guild, locations)
            message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
            await redis_client.set_alert_message(guild.id, channel.id, message.id)

    @tasks.loop(time=datetime.time(hour=0, minute=0, tzinfo=TZ))
    async def reset_locations(self):
        await redis_client.clear_all_locations()
        await redis_client.clear_alert_messages()


async def setup(bot: commands.Bot):
    await bot.add_cog(SchedulerCog(bot))
