import discord
from discord import app_commands
from discord.ext import commands

import redis_client
from cogs.scheduler import update_alert_message


class LocationCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="위치", description="현재 위치를 저장합니다")
    @app_commands.describe(위치="현재 있는 곳 (예: 도서실)")
    @app_commands.guild_only()
    async def 위치(self, interaction: discord.Interaction, 위치: str):
        await redis_client.set_location(interaction.guild_id, interaction.user.id, 위치)
        await interaction.response.send_message(
            f"✅ 위치를 '{위치}'로 저장했습니다.", ephemeral=True
        )
        if interaction.guild is not None:
            await update_alert_message(interaction.guild)


async def setup(bot: commands.Bot):
    await bot.add_cog(LocationCog(bot))
