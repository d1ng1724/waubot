from unittest.mock import AsyncMock, MagicMock

import discord
import pytest

import redis_client
from cogs.settings import SettingsCog


@pytest.fixture
def interaction(make_guild):
    it = MagicMock()
    it.guild_id = 1
    it.guild = make_guild(1)
    it.response.defer = AsyncMock()
    it.followup.send = AsyncMock()
    return it


def 채널(**권한):
    ch = MagicMock(id=555)
    ch.mention = "#알림"
    ch.permissions_for.return_value = discord.Permissions(**권한)
    return ch


전체_권한 = dict(view_channel=True, send_messages=True, embed_links=True)


async def test_권한이_있으면_채널을_저장한다(fake_redis, interaction):
    await SettingsCog.채널설정.callback(SettingsCog(MagicMock()), interaction, 채널(**전체_권한))

    assert await redis_client.get_guild_channel(1) == 555
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


@pytest.mark.parametrize(
    "빠진_권한, 안내",
    [
        ("view_channel", "채널 보기"),
        ("send_messages", "메시지 보내기"),
        ("embed_links", "링크 첨부"),
    ],
)
async def test_권한이_없으면_저장하지_않고_이유를_알린다(fake_redis, interaction, 빠진_권한, 안내):
    # 저장만 성공하면 관리자는 설정이 된 줄 알고, 실패는 다음 알림 시각의 로그에만 남는다
    권한 = {**전체_권한, 빠진_권한: False}

    await SettingsCog.채널설정.callback(SettingsCog(MagicMock()), interaction, 채널(**권한))

    assert await redis_client.get_guild_channel(1) is None
    assert 안내 in interaction.followup.send.await_args.args[0]


def test_manage_guild_권한과_길드_전용이_선언돼_있다():
    assert SettingsCog.채널설정.guild_only is True
    assert SettingsCog.채널설정.default_permissions.manage_guild is True
