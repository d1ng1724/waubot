from unittest.mock import AsyncMock, MagicMock

import discord
import pytest
from discord import app_commands

import redis_client
from cogs import location as location_module
from cogs.location import MAX_LOCATION_LENGTH, LocationCog


@pytest.fixture
def interaction(make_guild):
    it = MagicMock()
    it.guild_id = 1
    it.user.id = 100
    it.guild = make_guild(1)
    it.response.defer = AsyncMock()
    it.followup.send = AsyncMock()
    return it


async def test_위치를_저장하고_본인에게만_확인을_보낸다(fake_redis, interaction, monkeypatch):
    monkeypatch.setattr(location_module, "update_alert_message", AsyncMock())

    await LocationCog.위치.callback(LocationCog(MagicMock()), interaction, "도서실")

    assert await redis_client.get_all_locations(1) == {100: "도서실"}
    assert interaction.followup.send.await_args.kwargs["ephemeral"] is True


async def test_저장_후_기존_알림_메시지를_갱신한다(fake_redis, interaction, monkeypatch):
    갱신 = AsyncMock()
    monkeypatch.setattr(location_module, "update_alert_message", 갱신)

    await LocationCog.위치.callback(LocationCog(MagicMock()), interaction, "도서실")

    갱신.assert_awaited_once_with(interaction.guild)


def test_입력_길이_제한이_디스코드에_실제로_전달된다():
    # 내부 속성이 아니라 실제 전송 페이로드를 확인한다.
    # 제한이 빠지면 한 명이 임베드 4096자를 넘겨 길드 전체 알림을 막을 수 있다
    tree = app_commands.CommandTree(discord.Client(intents=discord.Intents.none()))
    option = LocationCog.위치.to_dict(tree)["options"][0]

    assert option["min_length"] == 1
    assert option["max_length"] == MAX_LOCATION_LENGTH


def test_DM에서는_사용할_수_없다():
    assert LocationCog.위치.guild_only is True
