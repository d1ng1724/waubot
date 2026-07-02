---
name: api-design
description: Discord 슬래시 명령어 설계 가이드 — 명령어/파라미터 네이밍, 응답 방식(ephemeral 여부), 에러 처리, 임베드 포맷.
---

# Discord 슬래시 명령어 설계 가이드

## 명령어 네이밍

- 한글 명령어 사용: `/위치`, 동작이 명확한 단어 하나
- 파라미터는 `app_commands.describe`로 설명 추가 (디스코드 클라이언트에 노출됨)
- 길드 전용 기능은 `interaction.guild_id`가 `None`인 경우(DM)를 항상 고려

```python
@app_commands.command(name="위치", description="현재 위치를 저장합니다")
@app_commands.describe(위치="현재 있는 곳 (예: 도서실)")
async def 위치(self, interaction: discord.Interaction, 위치: str):
    ...
```

## 응답 방식

- 본인만 봐도 되는 확인/에러 메시지 → `ephemeral=True`
- 채널 전체에 공지할 내용(정기 알림 등) → 일반 메시지 또는 `discord.Embed`
- 3초 안에 응답이 끝나지 않는 작업은 `interaction.response.defer()` 후 `interaction.followup.send()` 사용

## 에러 처리

- 명령어 본문은 `try/except`로 감싸고, 사용자에게는 ephemeral 메시지로 실패 사실만 안내 (내부 예외 메시지를 그대로 노출하지 않음)
- Redis 연결 실패 등 외부 의존성 오류는 cog 레벨에서 로깅 후 "잠시 후 다시 시도해주세요" 같은 일반화된 안내

```python
try:
    await redis_client.set_location(interaction.guild_id, interaction.user.id, 위치)
except redis.RedisError:
    logging.exception("redis 저장 실패")
    await interaction.response.send_message("저장에 실패했습니다. 잠시 후 다시 시도해주세요.", ephemeral=True)
    return
```

## 응답 포맷

- 단순 확인: 텍스트 메시지 (`✅ 위치를 '{값}'로 저장했습니다.`)
- 목록형 데이터(전체 위치 알림 등): `discord.Embed`로 제목 + 줄바꿈 본문
- 데이터가 없는 경우 빈 임베드 대신 명확한 안내 문구로 대체 (`cogs/scheduler.py`의 "아직 위치를 등록한 사람이 없습니다" 참고)

## 명령어 동기화

- 봇이 여러 서버에 초대 링크로 추가되는 구조라면 `bot.tree.sync()`로 전역 동기화 (반영까지 최대 1시간 소요될 수 있음)
- 개발 중 빠른 반영이 필요하면 특정 길드에만 `tree.sync(guild=...)`로 동기화 (`bot.py` 참고)
