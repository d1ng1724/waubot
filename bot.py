import logging

import discord
from discord.ext import commands

import config

logging.basicConfig(level=logging.INFO)

intents = discord.Intents.default()


class WauBot(commands.Bot):
    def __init__(self):
        super().__init__(command_prefix=commands.when_mentioned, intents=intents)

    async def setup_hook(self):
        await self.load_extension("cogs.location")
        await self.load_extension("cogs.scheduler")
        await self.load_extension("cogs.settings")
        await self.tree.sync()


bot = WauBot()


@bot.event
async def on_ready():
    logging.info("로그인 완료: %s (id=%s)", bot.user, bot.user.id)


if __name__ == "__main__":
    bot.run(config.DISCORD_TOKEN)
