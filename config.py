import os

from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))

def _parse_alert_times(raw: str) -> list[tuple[int, int]]:
    times = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        hour, minute = part.split(":")
        times.append((int(hour), int(minute)))
    return times


ALERT_TIMES = _parse_alert_times(os.getenv("ALERT_TIMES", "09:00"))
TIMEZONE = os.getenv("TIMEZONE", "Asia/Seoul")
