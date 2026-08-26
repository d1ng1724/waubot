import redis.asyncio as redis

import config

client = redis.Redis(
    host=config.REDIS_HOST,
    port=config.REDIS_PORT,
    db=config.REDIS_DB,
    decode_responses=True,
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
        user_id = int(key.rsplit(":", 1)[1])
        locations[user_id] = await client.get(key)
    return locations


async def clear_all_locations() -> None:
    keys = [key async for key in client.scan_iter(match="location:*")]
    if keys:
        await client.delete(*keys)


async def set_guild_channel(guild_id: int, channel_id: int) -> None:
    await client.set(_channel_key(guild_id), channel_id)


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
