import os

from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))

# DEBUG로 올리면 discord.py의 rate limit 대기까지 로그에 남는다
LOG_LEVEL = os.getenv("LOG_LEVEL", "INFO").upper()

def _parse_alert_times(raw: str) -> list[tuple[int, int]]:
    """`"09:00,18:00"` 형태를 `[(9, 0), (18, 0)]`으로 파싱한다.

    잘못된 값은 기동 시점에 무엇이 왜 틀렸는지 밝히고 죽는다.
    검증 없이 넘기면 tasks.loop 생성 지점에서 맥락 없는 ValueError로 터진다.
    """
    times = []
    for part in raw.split(","):
        part = part.strip()
        if not part:
            continue
        try:
            hour, minute = (int(value) for value in part.split(":"))
        except ValueError:
            raise ValueError(
                f"ALERT_TIMES 형식 오류: {part!r} — 'HH:MM' 형태여야 합니다 (예: 09:00,18:00)"
            ) from None
        if not (0 <= hour <= 23 and 0 <= minute <= 59):
            raise ValueError(
                f"ALERT_TIMES 범위 오류: {part!r} — 00:00~23:59 사이여야 합니다"
            )
        times.append((hour, minute))
    if not times:
        raise ValueError("ALERT_TIMES가 비어 있습니다 — 최소 한 개의 'HH:MM'이 필요합니다")
    return times


ALERT_TIMES = _parse_alert_times(os.getenv("ALERT_TIMES", "09:00"))
TIMEZONE = os.getenv("TIMEZONE", "Asia/Seoul")
