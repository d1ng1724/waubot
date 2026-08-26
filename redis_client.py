import redis.asyncio as redis

import config

client = redis.Redis(
    host=config.REDIS_HOST,
    port=config.REDIS_PORT,
    db=config.REDIS_DB,
    decode_responses=True,
    # 타임아웃이 없으면 Redis가 응답하지 않을 때 명령어가 무한정 매달린다.
    # 인터랙션 기한(3초)보다는 길게, 그러나 반드시 끝나도록 잡는다
    socket_connect_timeout=5,
    socket_timeout=5,
)


def _key(guild_id: int, user_id: int) -> str:
    return f"location:{guild_id}:{user_id}"


def _channel_key(guild_id: int) -> str:
    return f"guild:{guild_id}:channel"


def _alert_message_key(guild_id: int) -> str:
    return f"alert:{guild_id}:message"


async def set_location(guild_id: int, user_id: int, location: str) -> None:
    await client.set(_key(guild_id, user_id), location)


async def get_all_locations(guild_id: int) -> dict[int, str]:
    locations: dict[int, str] = {}
    async for key in client.scan_iter(match=f"location:{guild_id}:*"):
        value = await client.get(key)
        # SCAN 순회 도중 자정 초기화가 끼어들면 키가 사라져 None이 온다.
        # 그대로 담으면 임베드에 "이름 - None"이 찍힌다
        if value is None:
            continue
        locations[int(key.rsplit(":", 1)[1])] = value
    # SCAN 순서는 비결정적이다. 정렬하지 않으면 알림을 갱신할 때마다 줄 순서가 뒤바뀐다
    return dict(sorted(locations.items()))


async def clear_all_locations() -> None:
    keys = [key async for key in client.scan_iter(match="location:*")]
    if keys:
        await client.delete(*keys)


async def set_guild_channel(guild_id: int, channel_id: int) -> None:
    previous = await get_guild_channel(guild_id)
    await client.set(_channel_key(guild_id), channel_id)
    # 채널이 바뀌면 이전 채널에 남은 알림 메시지 참조는 무효다.
    # 지우지 않으면 이후 /위치가 옛 채널의 메시지를 계속 수정한다
    if previous is not None and previous != channel_id:
        await client.delete(_alert_message_key(guild_id))


async def get_guild_channel(guild_id: int) -> int | None:
    value = await client.get(_channel_key(guild_id))
    return int(value) if value else None


async def set_alert_message(guild_id: int, channel_id: int, message_id: int) -> None:
    await client.set(_alert_message_key(guild_id), f"{channel_id}:{message_id}")


async def get_alert_message(guild_id: int) -> tuple[int, int] | None:
    value = await client.get(_alert_message_key(guild_id))
    if not value:
        return None
    channel_id, message_id = value.split(":")
    return int(channel_id), int(message_id)


async def clear_alert_messages() -> None:
    keys = [key async for key in client.scan_iter(match="alert:*")]
    if keys:
        await client.delete(*keys)
