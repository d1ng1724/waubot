import asyncio
import logging
import socket
import time

import aiohttp
import discord
from discord import app_commands
from discord.ext import commands

import config
import redis_client

# 인터랙션 지연을 구간별로 읽으려면 타임스탬프가 필요하다
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s %(message)s",
)
# discord.http는 rate limit 대기를 DEBUG로 남긴다. 지연 원인이 라이브러리 내부일 때 필요하다
logging.getLogger("discord.http").setLevel(
    logging.DEBUG if config.LOG_LEVEL == "DEBUG" else logging.INFO
)

log = logging.getLogger(__name__)

intents = discord.Intents.default()


async def on_app_command_error(
    interaction: discord.Interaction, error: app_commands.AppCommandError
):
    # Redis 장애 등으로 명령어가 실패하면 사용자에게는 아무 응답도 가지 않는다.
    # 원인은 로그로 남기고, 사용자에게는 내부 정보를 노출하지 않는 안내만 보낸다
    command = interaction.command.name if interaction.command else "unknown"
    log.error(
        "명령어 실행 실패 (command=%s, guild_id=%s, 경과=%.2fs, 게이트웨이=%.2fs)",
        command,
        interaction.guild_id,
        (discord.utils.utcnow() - interaction.created_at).total_seconds(),
        interaction.client.latency,
        exc_info=error,
    )

    message = "⚠️ 처리 중 오류가 발생했습니다. 잠시 후 다시 시도해주세요."
    try:
        if interaction.response.is_done():
            await interaction.followup.send(message, ephemeral=True)
        else:
            await interaction.response.send_message(message, ephemeral=True)
    except discord.HTTPException:
        # 인터랙션 토큰이 이미 만료된 경우. 원인은 위에서 이미 기록했다
        log.warning("오류 안내 전송 실패 (command=%s)", command)


def _build_http_trace() -> aiohttp.TraceConfig:
    """요청 한 건을 DNS·커넥션·전송 단계로 쪼개 로그로 남긴다.

    어느 단계에서 시간이 새는지는 총 소요 시간만으로는 알 수 없다.
    """
    trace = aiohttp.TraceConfig()

    async def on_start(session, ctx, params):
        ctx.started = time.monotonic()
        ctx.url = params.url.path
        log.info("http 시작 %s %s", params.method, ctx.url)

    def stage(name):
        async def hook(session, ctx, params):
            log.info("http %-22s +%.2fs %s", name, time.monotonic() - ctx.started, ctx.url)

        return hook

    trace.on_request_start.append(on_start)
    trace.on_connection_queued_start.append(stage("connection_queued_start"))
    trace.on_connection_queued_end.append(stage("connection_queued_end"))
    trace.on_connection_create_start.append(stage("connection_create_start"))
    trace.on_dns_resolvehost_start.append(stage("dns_start"))
    trace.on_dns_resolvehost_end.append(stage("dns_end"))
    trace.on_connection_create_end.append(stage("connection_create_end"))
    trace.on_connection_reuseconn.append(stage("connection_reuse"))
    trace.on_request_chunk_sent.append(stage("chunk_sent"))
    trace.on_response_chunk_received.append(stage("chunk_received"))
    trace.on_request_end.append(stage("request_end"))
    return trace


class WauBot(commands.Bot):
    def __init__(self, connector: aiohttp.BaseConnector):
        super().__init__(
            command_prefix=commands.when_mentioned,
            intents=intents,
            connector=connector,
            http_trace=_build_http_trace() if config.LOG_LEVEL == "DEBUG" else None,
        )

    async def setup_hook(self):
        self.tree.error(on_app_command_error)
        await self.load_extension("cogs.location")
        await self.load_extension("cogs.scheduler")
        await self.load_extension("cogs.settings")
        synced = await self.tree.sync()
        # 명령어가 디스코드에 안 보일 때 원인이 동기화인지 권한 필터인지 구분할 근거가 된다
        log.info("명령어 동기화 완료: %s", [c.name for c in synced])

    async def on_interaction(self, interaction: discord.Interaction):
        # 10062(Unknown interaction)는 콜백이 늦은 게 아니라 인터랙션이 늦게 도착해서 나기도 한다.
        # 둘을 구분하려면 디스코드가 인터랙션을 만든 시각과 지금의 차이를 봐야 한다
        delay = (discord.utils.utcnow() - interaction.created_at).total_seconds()
        log.info(
            "인터랙션 수신 (command=%s, 도착지연=%.2fs, 게이트웨이=%.2fs)",
            interaction.command.name if interaction.command else "unknown",
            delay,
            self.latency,
        )

    async def on_ready(self):
        log.info("로그인 완료: %s (id=%s)", self.user, self.user.id)

    async def close(self):
        # 봇을 먼저 닫고 Redis 커넥션 풀을 정리한다. 순서를 바꾸면 종료 처리 중
        # 남은 Redis 호출이 닫힌 풀에 걸린다
        await super().close()
        await redis_client.client.aclose()


async def _probe():
    """봇과 같은 프로세스에서 새 커넥션 비용을 잰다.

    별도 프로세스로 잰 값과 봇 안에서 관측되는 값이 어긋나 원인을 좁힐 수 없었다.
    """
    for label, family in (("기본", 0), ("ipv4", socket.AF_INET)):
        for _ in range(2):
            conn = aiohttp.TCPConnector(family=family)
            started = time.monotonic()
            try:
                async with aiohttp.ClientSession(connector=conn) as session:
                    async with session.get("https://discord.com/api/v10/gateway") as r:
                        await r.read()
                log.info("probe %-4s %.2fs", label, time.monotonic() - started)
            except Exception as e:
                log.info("probe %-4s 실패 %.2fs %s", label, time.monotonic() - started, e)


async def main():
    # family를 비워 두면 aiohttp의 주소 선택 단계에서 커넥션 하나당 3초 이상이 샌다.
    # 인터랙션 응답 기한이 3초라, 유휴 뒤 첫 defer가 그대로 10062로 죽는다.
    # 디스코드는 IPv4로 충분히 붙으므로 AF_INET으로 고정한다
    connector = aiohttp.TCPConnector(family=socket.AF_INET)
    if config.LOG_LEVEL == "DEBUG":
        await _probe()
    async with WauBot(connector) as bot:
        log.info(
            "커넥터 적용 확인: family=%s, 동일객체=%s",
            getattr(bot.http.connector, "_family", "없음"),
            bot.http.connector is connector,
        )
        await bot.start(config.DISCORD_TOKEN)


if __name__ == "__main__":
    asyncio.run(main())
