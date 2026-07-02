import os

from dotenv import load_dotenv

load_dotenv()

DISCORD_TOKEN = os.environ["DISCORD_TOKEN"]

REDIS_HOST = os.getenv("REDIS_HOST", "localhost")
REDIS_PORT = int(os.getenv("REDIS_PORT", "6379"))
REDIS_DB = int(os.getenv("REDIS_DB", "0"))

ALERT_HOUR = int(os.getenv("ALERT_HOUR", "9"))
ALERT_MINUTE = int(os.getenv("ALERT_MINUTE", "0"))
TIMEZONE = os.getenv("TIMEZONE", "Asia/Seoul")
