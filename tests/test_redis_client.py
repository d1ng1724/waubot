import pytest

import redis_client

pytestmark = pytest.mark.usefixtures("fake_redis")


async def test_위치를_저장하고_조회한다():
    await redis_client.set_location(1, 100, "도서실")
    assert await redis_client.get_all_locations(1) == {100: "도서실"}


async def test_길드별로_데이터가_섞이지_않는다():
    await redis_client.set_location(1, 100, "도서실")
    await redis_client.set_location(2, 100, "체육관")
    assert await redis_client.get_all_locations(1) == {100: "도서실"}
    assert await redis_client.get_all_locations(2) == {100: "체육관"}


async def test_조회_결과는_SCAN_순서와_무관하게_정렬된다(fake_redis, monkeypatch):
    # SCAN 순서는 비결정적이다. 정렬이 없으면 알림을 갱신할 때마다 줄 순서가 뒤바뀐다.
    # fakeredis는 마침 정렬된 순서를 돌려주므로, 일부러 역순으로 흘려보내 정렬을 검증한다
    for user_id in (100, 200, 300):
        await redis_client.set_location(1, user_id, f"방{user_id}")

    원래_scan = fake_redis.scan_iter

    def 역순_scan(match=None):
        async def _generator():
            keys = [key async for key in 원래_scan(match=match)]
            for key in sorted(keys, reverse=True):
                yield key

        return _generator()

    monkeypatch.setattr(fake_redis, "scan_iter", 역순_scan)
    assert list(await redis_client.get_all_locations(1)) == [100, 200, 300]


async def test_순회_도중_사라진_키는_건너뛴다(fake_redis, monkeypatch):
    # SCAN 직후 자정 초기화가 그 키를 지우면 GET이 None을 돌려준다.
    # 그대로 담으면 임베드에 "이름 - None"이 찍힌다
    await redis_client.set_location(1, 100, "도서실")
    await redis_client.set_location(1, 200, "체육관")

    original_get = fake_redis.get

    async def 사라진_키(key):
        return None if key.endswith(":200") else await original_get(key)

    monkeypatch.setattr(fake_redis, "get", 사라진_키)
    assert await redis_client.get_all_locations(1) == {100: "도서실"}


async def test_설정되지_않은_채널은_None이다():
    assert await redis_client.get_guild_channel(1) is None


async def test_알림_메시지_참조를_왕복한다():
    await redis_client.set_alert_message(1, 555, 999)
    assert await redis_client.get_alert_message(1) == (555, 999)
    assert await redis_client.get_alert_message(2) is None


async def test_자정_초기화는_채널_설정을_남긴다():
    await redis_client.set_location(1, 100, "도서실")
    await redis_client.set_alert_message(1, 555, 999)
    await redis_client.set_guild_channel(1, 555)

    await redis_client.clear_all_locations()
    await redis_client.clear_alert_messages()

    assert await redis_client.get_all_locations(1) == {}
    assert await redis_client.get_alert_message(1) is None
    assert await redis_client.get_guild_channel(1) == 555   # 영구 데이터는 유지


async def test_채널을_바꾸면_이전_알림_참조를_버린다():
    # 남겨두면 이후 /위치가 옛 채널의 메시지를 계속 수정한다
    await redis_client.set_guild_channel(1, 555)
    await redis_client.set_alert_message(1, 555, 999)

    await redis_client.set_guild_channel(1, 777)

    assert await redis_client.get_guild_channel(1) == 777
    assert await redis_client.get_alert_message(1) is None


async def test_같은_채널을_다시_설정하면_알림_참조를_유지한다():
    # 오늘 발송된 메시지를 계속 갱신할 수 있어야 한다
    await redis_client.set_guild_channel(1, 555)
    await redis_client.set_alert_message(1, 555, 999)

    await redis_client.set_guild_channel(1, 555)

    assert await redis_client.get_alert_message(1) == (555, 999)
