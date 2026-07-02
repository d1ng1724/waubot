# 멀티 서버 지원 구현 스펙

## 목표

봇이 여러 Discord 서버에 동시에 들어가도 위치 데이터·알림 채널이 서버별로 완전히 독립되어야 한다.

## 결정 사항 요약

| 항목 | 결정 |
|------|------|
| 알림 채널 등록 방식 | `/채널설정` 슬래시 명령어 |
| 명령어 권한 | `manage_guild` 권한 보유자만 |
| 알림 시각 | 전체 공통 (ALERT_HOUR / ALERT_MINUTE 환경변수 유지) |
| 채널 미설정 서버 | 알림 스킵 (무시) |
| 자정 초기화 | 전체 `location:*` 일괄 삭제 유지 (변경 없음) |
| 채널 해제 기능 | 미구현 (나중에 추가) |
| DM에서 /위치 실행 | 무시 (guild_id is None 처리 없이 그냥 넘김) |

---

## 변경할 파일

### 1. `redis_client.py` — 길드별 채널 저장 함수 추가

새 Redis 키: `guild:{guild_id}:channel` (STRING, 채널 ID)

추가할 함수:
```python
def _channel_key(guild_id: int) -> str:
    return f"guild:{guild_id}:channel"

async def set_guild_channel(guild_id: int, channel_id: int) -> None:
    await client.set(_channel_key(guild_id), channel_id)

async def get_guild_channel(guild_id: int) -> int | None:
    value = await client.get(_channel_key(guild_id))
    return int(value) if value else None
```

`clear_all_locations()` 및 기존 함수는 변경 없음.

---

### 2. `cogs/settings.py` — 신규 파일

`/채널설정` 명령어를 담는 새 Cog.

```python
import discord
from discord import app_commands
from discord.ext import commands
import redis_client

class SettingsCog(commands.Cog):
    def __init__(self, bot: commands.Bot):
        self.bot = bot

    @app_commands.command(name="채널설정", description="위치 알림을 받을 채널을 설정합니다")
    @app_commands.describe(채널="알림을 받을 채널")
    @app_commands.default_permissions(manage_guild=True)
    async def 채널설정(self, interaction: discord.Interaction, 채널: discord.TextChannel):
        await redis_client.set_guild_channel(interaction.guild_id, 채널.id)
        await interaction.response.send_message(
            f"✅ 알림 채널을 {채널.mention}으로 설정했습니다.", ephemeral=True
        )

async def setup(bot: commands.Bot):
    await bot.add_cog(SettingsCog(bot))
```

---

### 3. `cogs/scheduler.py` — send_locations 변경

`config.ALERT_CHANNEL_ID` 의존성 제거.  
`bot.guilds`를 순회하며 각 서버의 채널을 Redis에서 조회한 뒤 알림 전송.

```python
@tasks.loop(time=datetime.time(hour=config.ALERT_HOUR, minute=config.ALERT_MINUTE, tzinfo=TZ))
async def send_locations(self):
    for guild in self.bot.guilds:
        channel_id = await redis_client.get_guild_channel(guild.id)
        if channel_id is None:
            continue
        channel = guild.get_channel(channel_id)
        if channel is None:
            continue

        locations = await redis_client.get_all_locations(guild.id)
        if not locations:
            await channel.send("아직 위치를 등록한 사람이 없습니다.")
            continue

        lines = []
        for user_id, location in locations.items():
            member = guild.get_member(user_id)
            name = member.display_name if member else f"<@{user_id}>"
            lines.append(f"**{name}** - {location}")

        embed = discord.Embed(title="📍 현재 위치 알림", description="\n".join(lines))
        await channel.send(embed=embed)
```

`reset_locations`는 변경 없음.

---

### 4. `bot.py` — settings cog 로드 추가

```python
async def setup_hook(self):
    await self.load_extension("cogs.location")
    await self.load_extension("cogs.scheduler")
    await self.load_extension("cogs.settings")   # 추가
    await self.tree.sync()
```

---

### 5. `config.py` — ALERT_CHANNEL_ID 제거

```python
# 삭제할 줄
ALERT_CHANNEL_ID = int(os.environ["ALERT_CHANNEL_ID"])
```

`scheduler.py`에서도 `config.ALERT_CHANNEL_ID` 참조가 사라지므로 임포트 사용처 확인 후 제거.

---

### 6. `.env.example` — ALERT_CHANNEL_ID 줄 제거

```
# 삭제
ALERT_CHANNEL_ID=
```

---

## 새 Redis 키 목록

| 키 패턴 | 자료구조 | 초기화 대상 |
|---------|----------|-------------|
| `location:{guild_id}:{user_id}` | STRING | 자정 `clear_all_locations()` |
| `guild:{guild_id}:channel` | STRING | 영구 보관 (자정 초기화 대상 아님) |

`clear_all_locations()`의 `match="location:*"` 패턴은 `guild:*` 키를 건드리지 않으므로 별도 처리 불필요.

---

## 구현 순서

1. `redis_client.py` — `set_guild_channel`, `get_guild_channel` 추가
2. `cogs/settings.py` — 신규 파일 생성
3. `cogs/scheduler.py` — `send_locations` 교체
4. `bot.py` — `cogs.settings` 로드 추가
5. `config.py` — `ALERT_CHANNEL_ID` 제거
6. `.env.example` — `ALERT_CHANNEL_ID` 제거

## 검증 방법

1. 봇을 두 서버에 초대
2. 각 서버에서 `/채널설정 #채널명` 실행 (관리자 권한 필요)
3. 각 서버 멤버들이 `/위치` 저장
4. 알림 시각에 각 서버의 설정 채널에 독립적으로 알림 도착 확인
5. `redis-cli get guild:{guild_id}:channel` 로 각 서버 채널 ID 확인
