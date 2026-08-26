import discord
from discord import app_commands
from discord.ext import commands

import redis_client


class SettingsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="채널설정", description="위치 알림을 받을 채널을 설정합니다")
    @app_commands.describe(채널="알림을 받을 채널")
    @app_commands.default_permissions(manage_guild=True)
    @app_commands.guild_only()
    async def 채널설정(self, interaction: discord.Interaction, 채널: discord.TextChannel):
        await redis_client.set_guild_channel(interaction.guild_id, 채널.id)
        await interaction.response.send_message(
            f"✅ 알림 채널을 {채널.mention}으로 설정했습니다.", ephemeral=True
        )


async def setup(bot: commands.Bot):
    await bot.add_cog(SettingsCog(bot))
