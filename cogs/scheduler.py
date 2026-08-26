import datetime
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

import config
import redis_client

TZ = ZoneInfo(config.TIMEZONE)
ALERT_TIMES = [datetime.time(hour=hour, minute=minute, tzinfo=TZ) for hour, minute in config.ALERT_TIMES]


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
            if not locations:
                await channel.send("아직 위치를 등록한 사람이 없습니다.")
                continue

            lines = []
            for user_id, location in locations.items():
                member = guild.get_member(user_id)
                name = member.display_name if member else f"<@{user_id}>"
                lines.append(f"**{name}** - {location}")

            embed = discord.Embed(title="📍 현재 위치 알림", description="\n".join(lines))
            await channel.send(embed=embed)

    @tasks.loop(time=datetime.time(hour=0, minute=0, tzinfo=TZ))
    async def reset_locations(self):
        await redis_client.clear_all_locations()


async def setup(bot: commands.Bot):
    await bot.add_cog(SchedulerCog(bot))
