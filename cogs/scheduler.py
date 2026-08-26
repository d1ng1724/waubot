import datetime
import logging
from zoneinfo import ZoneInfo

import discord
from discord.ext import commands, tasks

import config
import redis_client

log = logging.getLogger(__name__)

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
        log.warning(
            "알림 메시지 갱신 실패 - 채널을 찾을 수 없음 (guild_id=%s, channel_id=%s)",
            guild.id,
            channel_id,
        )
        return

    try:
        message = await channel.fetch_message(message_id)
    except (discord.NotFound, discord.Forbidden):
        log.warning(
            "알림 메시지 갱신 실패 - 메시지 조회 불가 (guild_id=%s, channel_id=%s, message_id=%s)",
            guild.id,
            channel_id,
            message_id,
        )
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
            # 한 길드의 실패가 나머지 길드와 이후 회차까지 막지 않도록 길드 단위로 격리한다
            try:
                channel_id = await redis_client.get_guild_channel(guild.id)
                if channel_id is None:
                    log.debug("알림 채널 미설정으로 건너뜀 (guild_id=%s)", guild.id)
                    continue
                channel = guild.get_channel(channel_id)
                if channel is None:
                    log.warning(
                        "알림 전송 건너뜀 - 채널을 찾을 수 없음 (guild_id=%s, channel_id=%s)",
                        guild.id,
                        channel_id,
                    )
                    continue

                locations = await redis_client.get_all_locations(guild.id)
                embed = _build_embed(guild, locations)
                message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
                await redis_client.set_alert_message(guild.id, channel.id, message.id)
                log.info(
                    "알림 전송 완료 (guild_id=%s, channel_id=%s, message_id=%s, count=%d)",
                    guild.id,
                    channel.id,
                    message.id,
                    len(locations),
                )
            except Exception:
                log.exception("알림 전송 실패 (guild_id=%s)", guild.id)

    @tasks.loop(time=datetime.time(hour=0, minute=0, tzinfo=TZ))
    async def reset_locations(self):
        # 초기화 실패로 루프가 죽으면 다음 날부터 전날 위치가 계속 남는다
        try:
            await redis_client.clear_all_locations()
            await redis_client.clear_alert_messages()
            log.info("위치·알림 메시지 초기화 완료")
        except Exception:
            log.exception("위치·알림 메시지 초기화 실패")


async def setup(bot: commands.Bot):
    await bot.add_cog(SchedulerCog(bot))
