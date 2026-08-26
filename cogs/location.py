import discord
from discord import app_commands
from discord.ext import commands

import redis_client
from cogs.scheduler import MAX_LOCATION_LENGTH, update_alert_message


class LocationCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="위치", description="현재 위치를 저장합니다")
    @app_commands.describe(위치="현재 있는 곳 (예: 도서실)")
    @app_commands.guild_only()
    async def 위치(
        self,
        interaction: discord.Interaction,
        # Discord 클라이언트 단에서 미리 잘라 준다. 여러 명이 등록해도 임베드 상한을 넘기지 않는다
        위치: app_commands.Range[str, 1, MAX_LOCATION_LENGTH],
    ):
        # Redis 왕복이 3초를 넘기면 인터랙션 토큰이 만료되므로 응답 자리부터 잡는다
        await interaction.response.defer(ephemeral=True)
        await redis_client.set_location(interaction.guild_id, interaction.user.id, 위치)
        await interaction.followup.send(
            f"✅ 위치를 '{위치}'로 저장했습니다.", ephemeral=True
        )
        if interaction.guild is not None:
            await update_alert_message(interaction.guild)


async def setup(bot: commands.Bot):
    await bot.add_cog(LocationCog(bot))
