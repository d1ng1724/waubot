import logging
import time

import discord
from discord import app_commands
from discord.ext import commands

import redis_client

log = logging.getLogger(__name__)


class SettingsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="채널설정", description="위치 알림을 받을 채널을 설정합니다")
    @app_commands.describe(채널="알림을 받을 채널")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def 채널설정(self, interaction: discord.Interaction, 채널: discord.TextChannel):
        # Redis 왕복을 응답보다 먼저 하면 3초 기한을 넘겨 10062(Unknown interaction)로 죽는다.
        # 어떤 분기로 가든 defer를 가장 먼저 잡아 둔다
        started = time.monotonic()
        try:
            await interaction.response.defer(ephemeral=True)
        finally:
            log.info("defer 소요 %.2fs", time.monotonic() - started)

        # 권한을 확인하지 않으면 설정은 성공한 것처럼 보이고, 실패는 다음 알림 시각의
        # 로그에만 남는다. 관리자가 그 자리에서 알 수 있도록 미리 막는다
        permissions = 채널.permissions_for(interaction.guild.me)
        missing = [
            name
            for name, granted in (
                ("채널 보기", permissions.view_channel),
                ("메시지 보내기", permissions.send_messages),
                ("링크 첨부", permissions.embed_links),
            )
            if not granted
        ]
        if missing:
            await interaction.followup.send(
                f"⚠️ {채널.mention}에 알림을 보낼 수 없습니다. 부족한 권한: {', '.join(missing)}",
                ephemeral=True,
            )
            return

        await redis_client.set_guild_channel(interaction.guild_id, 채널.id)
        await interaction.followup.send(
            f"✅ 알림 채널을 {채널.mention}으로 설정했습니다.", ephemeral=True
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(SettingsCog(bot))
