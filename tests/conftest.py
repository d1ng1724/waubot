import os

# config는 import 시점에 DISCORD_TOKEN을 요구한다. 개발자의 .env 유무에 테스트가
# 흔들리지 않도록 먼저 채워 둔다(load_dotenv는 기존 환경변수를 덮어쓰지 않는다).
os.environ.setdefault("DISCORD_TOKEN", "test-token")
os.environ.setdefault("ALERT_TIMES", "09:00")
os.environ.setdefault("TIMEZONE", "Asia/Seoul")

from unittest.mock import MagicMock  # noqa: E402

import fakeredis  # noqa: E402
import pytest  # noqa: E402

import redis_client  # noqa: E402


@pytest.fixture
async def fake_redis(monkeypatch):
    """redis_client의 전역 커넥션을 테스트마다 격리된 fakeredis로 교체한다.

    redis_client의 함수들은 호출 시점에 모듈 전역 `client`를 조회하므로
    속성 교체만으로 scheduler/location/settings까지 전부 가짜 Redis를 쓰게 된다.
    """
    fake = fakeredis.FakeAsyncRedis(decode_responses=True)
    monkeypatch.setattr(redis_client, "client", fake)
    yield fake
    await fake.aclose()


@pytest.fixture
def make_guild():
    """discord.Guild 스텁 팩토리.

    get_member는 기본적으로 None을 돌려준다 - members 인텐트가 없는 실제 운영 상황과 같다.
    """
    def _make(guild_id: int = 1, members: dict | None = None):
        members = members or {}
        guild = MagicMock()
        guild.id = guild_id
        guild.get_member.side_effect = lambda user_id: members.get(user_id)
        guild.get_channel.return_value = None
        return guild

    return _make


@pytest.fixture
def member():
    """표시 이름을 가진 캐시된 멤버 스텁."""
    def _make(display_name: str):
        m = MagicMock()
        m.display_name = display_name
        return m

    return _make
