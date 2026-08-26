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


MAX_LOCATION_LENGTH = 50
MAX_DISPLAY_NAME_LENGTH = 32
# 임베드 description 상한은 4096자다. 말줄임 줄을 넣을 여유를 남겨 둔다
_DESCRIPTION_BUDGET = 4000


def _sanitize(text: str, limit: int) -> str:
    """사용자가 제어하는 문자열을 임베드에 넣기 전에 정규화한다.

    개행·연속 공백을 접어 다른 사람의 줄을 위조하지 못하게 하고, 길이를 자른 뒤
    마크다운을 이스케이프한다(자르기가 먼저여야 이스케이프 백슬래시가 끊기지 않는다).
    """
    collapsed = " ".join(text.split())[:limit]
    return discord.utils.escape_markdown(collapsed)


def _build_embed(guild: discord.Guild, locations: dict[int, str]) -> discord.Embed:
    if not locations:
        description = "아직 위치를 등록한 사람이 없습니다."
    else:
        lines = []
        used = 0
        for user_id, location in locations.items():
            member = guild.get_member(user_id)
            name = _sanitize(member.display_name, MAX_DISPLAY_NAME_LENGTH) if member else f"<@{user_id}>"
            line = f"**{name}** - {_sanitize(location, MAX_LOCATION_LENGTH)}"
            # 한 줄이라도 상한을 넘기면 전송 자체가 400으로 실패하므로 잘라서라도 보낸다
            if used + len(line) + 1 > _DESCRIPTION_BUDGET:
                lines.append(f"… 외 {len(locations) - len(lines)}명")
                break
            lines.append(line)
            used += len(line) + 1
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
    try:
        await message.edit(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    except discord.HTTPException:
        # 이 함수는 /위치 처리 도중 호출된다. 여기서 예외가 새어 나가면
        # 저장은 끝났는데 명령어가 오류로 끝난 것처럼 보인다
        log.warning(
            "알림 메시지 갱신 실패 - 수정 거부 (guild_id=%s, channel_id=%s, message_id=%s)",
            guild.id,
            channel_id,
            message_id,
        )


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

    @send_locations.before_loop
    async def _before_send_locations(self):
        # cog_load()는 setup_hook 단계, 즉 READY 이전에 실행된다.
        # 길드 캐시가 빈 상태로 알림 시각을 맞으면 아무 로그 없이 회차가 통째로 유실된다
        await self.bot.wait_until_ready()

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
