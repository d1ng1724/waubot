from unittest.mock import AsyncMock, MagicMock, Mock

import discord
import pytest
from discord import app_commands

import redis_client
from cogs.scheduler import SchedulerCog, _build_embed, _sanitize, update_alert_message


def _http_error(exc_type, status):
    return exc_type(Mock(status=status, reason="테스트"), "테스트")


def _interaction(guild, *, administrator=True):
    """/알림 호출용 Interaction 스텁."""
    interaction = MagicMock()
    interaction.guild = guild
    interaction.guild_id = guild.id
    interaction.user.guild_permissions.administrator = administrator
    interaction.response.send_message = AsyncMock()
    interaction.response.defer = AsyncMock()
    interaction.followup.send = AsyncMock()
    return interaction


# ---------------------------------------------------------------- _sanitize

def test_개행과_연속_공백을_접는다():
    # 개행을 남기면 다른 사람의 줄을 위조할 수 있다
    assert "\n" not in _sanitize("도서실\n**김철수** - 조퇴", 50)


def test_마크다운을_무력화한다():
    out = _sanitize("**김철수**", 50)
    assert "**" not in out
    assert "김철수" in out


def test_평범한_입력은_그대로_둔다():
    assert _sanitize("정상 위치", 50) == "정상 위치"


def test_길이를_제한한다():
    assert _sanitize("가" * 100, 50).count("가") == 50


def test_이스케이프보다_자르기가_먼저다():
    # 순서가 반대면 50번째 문자가 이스케이프 대상일 때 백슬래시만 남고 잘린다
    assert _sanitize("가" * 49 + "*", 50).endswith(r"\*")


# -------------------------------------------------------------- _build_embed

def test_등록자가_없으면_안내_문구를_쓴다(make_guild):
    assert _build_embed(make_guild(), {}).description == "아직 위치를 등록한 사람이 없습니다."


def test_캐시된_멤버는_표시_이름을_쓴다(make_guild, member):
    guild = make_guild(members={100: member("철수")})
    assert _build_embed(guild, {100: "도서실"}).description == "**철수** - 도서실"


def test_캐시에_없으면_멘션으로_대체한다(make_guild):
    # members 인텐트가 없는 실제 운영 상황
    assert _build_embed(make_guild(), {100: "도서실"}).description == "**<@100>** - 도서실"


def test_위치값의_줄_위조를_막는다(make_guild):
    embed = _build_embed(make_guild(), {100: "도서실\n**관리자** - 조퇴"})
    assert len(embed.description.splitlines()) == 1
    assert "**관리자**" not in embed.description


def test_닉네임의_마크다운도_이스케이프한다(make_guild, member):
    guild = make_guild(members={100: member("**관리자**")})
    embed = _build_embed(guild, {100: "도서실"})
    assert discord.utils.escape_markdown("**관리자**") in embed.description


def test_인원이_많아도_임베드_상한을_넘지_않는다(make_guild):
    # 상한을 넘기면 channel.send가 400으로 실패해 그 길드는 알림을 통째로 못 받는다
    embed = _build_embed(make_guild(), {i: "도서실" * 8 for i in range(300)})
    assert len(embed.description) <= 4096
    assert embed.description.splitlines()[-1].startswith("… 외")


# ------------------------------------------------------- update_alert_message

async def test_발송된_알림이_없으면_아무것도_안_한다(fake_redis, make_guild):
    guild = make_guild()
    await update_alert_message(guild)
    guild.get_channel.assert_not_called()


async def test_기존_메시지를_최신_목록으로_수정한다(fake_redis, make_guild):
    await redis_client.set_alert_message(1, 555, 999)
    await redis_client.set_location(1, 100, "도서실")

    message = MagicMock(edit=AsyncMock())
    channel = MagicMock(fetch_message=AsyncMock(return_value=message))
    guild = make_guild()
    guild.get_channel.return_value = channel

    await update_alert_message(guild)

    kwargs = message.edit.await_args.kwargs
    assert kwargs["embed"].description == "**<@100>** - 도서실"
    assert kwargs["allowed_mentions"].users is False   # 멘션 차단 유지


async def test_채널이_사라져도_예외를_내지_않는다(fake_redis, make_guild):
    await redis_client.set_alert_message(1, 555, 999)
    guild = make_guild()
    guild.get_channel.return_value = None
    await update_alert_message(guild)


async def test_메시지가_삭제됐어도_예외를_내지_않는다(fake_redis, make_guild):
    await redis_client.set_alert_message(1, 555, 999)
    channel = MagicMock(
        fetch_message=AsyncMock(side_effect=_http_error(discord.NotFound, 404))
    )
    guild = make_guild()
    guild.get_channel.return_value = channel
    await update_alert_message(guild)


async def test_수정이_거부돼도_예외를_내지_않는다(fake_redis, make_guild):
    # 이 함수는 /위치 처리 도중 호출된다. 예외가 새면 저장은 끝났는데 명령어가 오류로 끝난다
    await redis_client.set_alert_message(1, 555, 999)
    message = MagicMock(edit=AsyncMock(side_effect=_http_error(discord.Forbidden, 403)))
    channel = MagicMock(fetch_message=AsyncMock(return_value=message))
    guild = make_guild()
    guild.get_channel.return_value = channel
    await update_alert_message(guild)


# ------------------------------------------------------------ send_locations

async def test_한_길드의_실패가_다른_길드를_막지_않는다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 501)
    await redis_client.set_guild_channel(2, 502)
    await redis_client.set_location(2, 100, "도서실")

    깨진_채널 = MagicMock(
        id=501, send=AsyncMock(side_effect=_http_error(discord.Forbidden, 403))
    )
    정상_채널 = MagicMock(id=502, send=AsyncMock(return_value=MagicMock(id=999)))

    g1, g2 = make_guild(1), make_guild(2)
    g1.get_channel.return_value = 깨진_채널
    g2.get_channel.return_value = 정상_채널

    cog = SchedulerCog(MagicMock(guilds=[g1, g2]))
    await SchedulerCog.send_locations.coro(cog)

    정상_채널.send.assert_awaited_once()
    assert await redis_client.get_alert_message(2) == (502, 999)
    assert await redis_client.get_alert_message(1) is None


async def test_채널_미설정_길드는_건너뛴다(fake_redis, make_guild):
    guild = make_guild(1)
    cog = SchedulerCog(MagicMock(guilds=[guild]))
    await SchedulerCog.send_locations.coro(cog)
    guild.get_channel.assert_not_called()


async def test_발송한_메시지를_참조로_기록한다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 555)
    채널 = MagicMock(id=555, send=AsyncMock(return_value=MagicMock(id=999)))
    guild = make_guild(1)
    guild.get_channel.return_value = 채널

    cog = SchedulerCog(MagicMock(guilds=[guild]))
    await SchedulerCog.send_locations.coro(cog)

    assert await redis_client.get_alert_message(1) == (555, 999)
    assert 채널.send.await_args.kwargs["allowed_mentions"].users is False


# ----------------------------------------------------------- reset_locations

async def test_자정_초기화는_일회성_키만_지운다(fake_redis):
    await redis_client.set_location(1, 100, "도서실")
    await redis_client.set_alert_message(1, 555, 999)
    await redis_client.set_guild_channel(1, 555)

    await SchedulerCog.reset_locations.coro(SchedulerCog(MagicMock()))

    assert await redis_client.get_all_locations(1) == {}
    assert await redis_client.get_alert_message(1) is None
    assert await redis_client.get_guild_channel(1) == 555


async def test_초기화가_실패해도_루프가_죽지_않는다(fake_redis, monkeypatch):
    # 여기서 예외가 새면 루프가 멈춰 다음 날부터 전날 위치가 계속 남는다
    monkeypatch.setattr(
        redis_client, "clear_all_locations", AsyncMock(side_effect=RuntimeError("redis down"))
    )
    await SchedulerCog.reset_locations.coro(SchedulerCog(MagicMock()))


# --------------------------------------------------------------------- /알림

async def test_수동_알림은_정기_알림과_같은_임베드를_보낸다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 555)
    await redis_client.set_location(1, 100, "도서실")
    채널 = MagicMock(id=555, send=AsyncMock(return_value=MagicMock(id=999, jump_url="http://x")))
    guild = make_guild(1)
    guild.get_channel.return_value = 채널
    interaction = _interaction(guild)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    kwargs = 채널.send.await_args.kwargs
    assert kwargs["embed"].description == "**<@100>** - 도서실"
    assert kwargs["allowed_mentions"].users is False
    assert await redis_client.get_alert_message(1) == (555, 999)
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


async def test_관리자가_아니면_전송하지_않는다(fake_redis, make_guild):
    # default_permissions는 서버 설정에서 뒤집힐 수 있다. 런타임 검사가 없으면 아무나 보낸다
    await redis_client.set_guild_channel(1, 555)
    채널 = MagicMock(id=555, send=AsyncMock())
    guild = make_guild(1)
    guild.get_channel.return_value = 채널
    interaction = _interaction(guild, administrator=False)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    채널.send.assert_not_awaited()
    args, kwargs = interaction.response.send_message.await_args
    assert "관리자" in args[0]
    assert kwargs["ephemeral"] is True


async def test_채널_미설정이면_설정을_안내한다(fake_redis, make_guild):
    guild = make_guild(1)
    interaction = _interaction(guild)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    guild.get_channel.assert_not_called()
    assert "/채널설정" in interaction.followup.send.await_args.args[0]


async def test_채널이_사라졌으면_안내한다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 555)
    guild = make_guild(1)
    guild.get_channel.return_value = None
    interaction = _interaction(guild)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    assert "/채널설정" in interaction.followup.send.await_args.args[0]
    assert await redis_client.get_alert_message(1) is None


async def test_전송_권한이_없으면_안내한다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 555)
    채널 = MagicMock(id=555, send=AsyncMock(side_effect=_http_error(discord.Forbidden, 403)))
    guild = make_guild(1)
    guild.get_channel.return_value = 채널
    interaction = _interaction(guild)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    assert "권한" in interaction.followup.send.await_args.args[0]
    assert await redis_client.get_alert_message(1) is None


async def test_등록자가_없어도_안내_임베드를_보낸다(fake_redis, make_guild):
    await redis_client.set_guild_channel(1, 555)
    채널 = MagicMock(id=555, send=AsyncMock(return_value=MagicMock(id=999, jump_url="http://x")))
    guild = make_guild(1)
    guild.get_channel.return_value = 채널
    interaction = _interaction(guild)

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), interaction)

    embed = 채널.send.await_args.kwargs["embed"]
    assert embed.description == "아직 위치를 등록한 사람이 없습니다."


async def test_수동_알림_이후_위치_갱신은_새_메시지를_수정한다(fake_redis, make_guild):
    # 참조를 덮어쓰지 않으면 /위치가 예전 메시지를 계속 고친다
    await redis_client.set_guild_channel(1, 555)
    await redis_client.set_alert_message(1, 555, 111)
    채널 = MagicMock(id=555, send=AsyncMock(return_value=MagicMock(id=999, jump_url="http://x")))
    guild = make_guild(1)
    guild.get_channel.return_value = 채널

    await SchedulerCog.알림.callback(SchedulerCog(MagicMock()), _interaction(guild))

    assert await redis_client.get_alert_message(1) == (555, 999)


def test_관리자_권한이_디스코드에_실제로_전달된다():
    # 내부 속성이 아니라 실제 전송 페이로드를 확인한다
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))
    payload = SchedulerCog.알림.to_dict(tree)

    assert int(payload["default_member_permissions"]) == discord.Permissions(administrator=True).value
    assert payload.get("options", []) == []


def test_DM에서는_사용할_수_없다():
    assert SchedulerCog.알림.guild_only is True
