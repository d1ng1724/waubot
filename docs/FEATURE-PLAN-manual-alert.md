# 기능 계획 — 수동 알림 전송(`/알림`)

> 작성: 2026-08-26 / 대상: `cogs/scheduler.py`, `tests/test_scheduler.py`
> 선행 문서: [`PROJECT.md`](./PROJECT.md), [`FIX-PLAN-scheduler-resilience.md`](./FIX-PLAN-scheduler-resilience.md)

## 목표

`ALERT_TIMES`를 기다리지 않고, 슬래시 명령어로 **스케줄러가 보내는 것과 완전히 동일한 알림**을
그 자리에서 보낸다. 서버 관리자(`administrator` 권한)만 실행할 수 있다.

## 왜 필요한가

- 알림 시각 전에 위치 현황을 즉시 공유하고 싶은 경우
- 봇 배포 직후 `/채널설정`이 제대로 됐는지 다음 날까지 기다리지 않고 확인
- 스케줄러 회차가 유실됐을 때(권한 상실·재시작 타이밍) 수동 복구

---

## 설계

### 명령어 사양

| 항목 | 값 |
|------|-----|
| 이름 | `/알림` |
| 설명 | `지금 바로 위치 알림을 보냅니다` |
| 파라미터 | 없음 |
| 소속 Cog | `SchedulerCog` (전송 로직과 같은 파일 — 재사용 대상이 바로 옆에 있다) |
| 데코레이터 | `@app_commands.default_permissions(administrator=True)` + `@app_commands.guild_only()` |
| 권한 | 서버 관리자 전용. 데코레이터 + 런타임 재검사 2중(아래 참조) |
| 응답 | 성공/실패 모두 `ephemeral=True`. 실제 알림은 설정된 채널로 임베드 전송 |

### 권한 — 2중 확인이 필요한 이유

`default_permissions`는 **명령어의 기본 노출 조건**일 뿐 강제 규칙이 아니다. 서버 관리자가
`서버 설정 > 연동 > 봇 > 명령어`에서 특정 역할·채널에 다시 허용하면 관리자가 아닌 사람도
명령어를 볼 수 있고 실행할 수 있다. 데코레이터만 믿으면 그 경로가 뚫린다.

따라서 명령어 본문 첫 줄에서 실제 권한을 다시 본다.

```python
if not interaction.user.guild_permissions.administrator:
    await interaction.response.send_message(
        "⚠️ 이 명령어는 서버 관리자만 사용할 수 있습니다.", ephemeral=True
    )
    return
```

`interaction.user`는 길드 컨텍스트에서 `discord.Member`이므로 `guild_permissions`를 바로 읽을 수 있다
(`guild_only()`가 DM 케이스를 차단하므로 `User`가 올 일은 없다). 별도 members 인텐트도 필요 없다 —
인터랙션 페이로드에 멤버 권한이 함께 온다.

> 대안으로 `@app_commands.checks.has_permissions(administrator=True)`를 쓸 수도 있지만,
> 실패 시 `MissingPermissions`가 `on_app_command_error`로 올라가 "처리 중 오류가 발생했습니다"라는
> 엉뚱한 안내가 나간다. 명시적 분기가 사용자 안내 면에서 낫다.

### 핵심: 전송 로직 추출

현재 `send_locations()`는 "채널 조회 → 위치 조회 → 임베드 전송 → 참조 저장"을 루프 본문에
인라인으로 갖고 있다. 명령어가 이걸 복제하면 임베드 포맷·`allowed_mentions`·`set_alert_message`가
두 곳에서 갈라진다. **길드 1개 처리 단위를 함수로 뽑고 양쪽이 호출한다.**

```python
class AlertNotSent(Exception):
    """알림을 보낼 수 없는 예상된 상황. message는 사용자에게 그대로 보여도 안전하다."""


async def send_alert(guild: discord.Guild) -> discord.Message:
    """길드 하나에 위치 알림을 보내고 메시지 참조를 저장한다."""
    channel_id = await redis_client.get_guild_channel(guild.id)
    if channel_id is None:
        raise AlertNotSent("알림 채널이 설정되지 않았습니다. 먼저 `/채널설정`을 실행해주세요.")

    channel = guild.get_channel(channel_id)
    if channel is None:
        raise AlertNotSent("설정된 알림 채널을 찾을 수 없습니다. `/채널설정`으로 다시 지정해주세요.")

    locations = await redis_client.get_all_locations(guild.id)
    embed = _build_embed(guild, locations)
    message = await channel.send(embed=embed, allowed_mentions=discord.AllowedMentions.none())
    await redis_client.set_alert_message(guild.id, channel.id, message.id)
    log.info(
        "알림 전송 완료 (guild_id=%s, channel_id=%s, message_id=%s, count=%d)",
        guild.id, channel.id, message.id, len(locations),
    )
    return message
```

`AlertNotSent`는 "전송 실패"가 아니라 **"보낼 조건이 아님"** 전용이다. `discord.Forbidden`,
`redis.RedisError` 같은 진짜 장애는 그대로 위로 던져 기존 처리(루프의 `except Exception`,
`bot.py`의 `on_app_command_error`)에 맡긴다. 두 경로를 섞으면 사용자에게 내부 오류 문구가 샌다.

### 스케줄러 루프 수정

```python
@tasks.loop(time=ALERT_TIMES)
async def send_locations(self):
    for guild in self.bot.guilds:
        try:
            await send_alert(guild)
        except AlertNotSent as e:
            # 설정 누락·채널 삭제는 정상 스킵이다. 매 회차 exception 스택을 남기지 않는다
            log.debug("알림 건너뜀 (guild_id=%s): %s", guild.id, e)
        except Exception:
            log.exception("알림 전송 실패 (guild_id=%s)", guild.id)
```

길드 단위 격리(`FIX-PLAN-scheduler-resilience.md` P1)는 그대로 유지된다.

### 명령어 구현

```python
@app_commands.command(name="알림", description="지금 바로 위치 알림을 보냅니다")
@app_commands.default_permissions(administrator=True)
@app_commands.guild_only()
async def 알림(self, interaction: discord.Interaction):
    # default_permissions는 서버 설정에서 뒤집을 수 있다. 여기서 실제 권한을 다시 본다
    if not interaction.user.guild_permissions.administrator:
        await interaction.response.send_message(
            "⚠️ 이 명령어는 서버 관리자만 사용할 수 있습니다.", ephemeral=True
        )
        return

    # 채널 전송 + Redis 왕복이 3초를 넘길 수 있다
    await interaction.response.defer(ephemeral=True)
    try:
        message = await send_alert(interaction.guild)
    except AlertNotSent as e:
        await interaction.followup.send(f"⚠️ {e}", ephemeral=True)
        return
    except discord.Forbidden:
        await interaction.followup.send(
            "⚠️ 알림 채널에 메시지를 보낼 권한이 없습니다.", ephemeral=True
        )
        return
    await interaction.followup.send(f"✅ 알림을 보냈습니다. {message.jump_url}", ephemeral=True)
```

`discord.Forbidden`만 따로 잡는 이유: 가장 흔한 실패이고 조치 방법이 명확하다. 그 외 예외는
`on_app_command_error`가 로깅 + 일반 안내를 담당하므로 여기서 중복 처리하지 않는다.

---

## 부수 효과 (의도된 동작)

1. **알림 메시지 참조가 갱신된다.** `send_alert()`가 `set_alert_message()`를 덮어쓰므로,
   이후 `/위치`는 **새로 보낸 메시지**를 수정한다. 직전 메시지는 그 시점 상태로 남아 굳는다.
   → 정기 알림과 동일한 규칙이므로 별도 처리하지 않는다.
2. **자정 초기화 대상 그대로.** `alert:{guild_id}:message` 키를 쓰므로 00:00에 함께 지워진다.
3. 위치가 하나도 없어도 "아직 위치를 등록한 사람이 없습니다." 임베드가 나간다.
   → 정기 알림과 동작을 일치시킨다(별도 분기 두지 않음).

## 받아들이는 위험

| 위험 | 판단 |
|------|------|
| 관리자가 알림 채널 도배 | **수용.** 관리자 전용이므로 남용 여지가 작다. 임베드 내용은 전부 봇이 생성하고 사용자 입력은 `_sanitize()` + `AllowedMentions.none()`을 거치므로 인젝션 위험은 없다. 문제가 되면 `@app_commands.checks.cooldown(1, 60, key=lambda i: i.guild_id)`를 얹는다 |
| 잦은 호출로 Discord rate limit | discord.py가 자체 큐잉·백오프 처리. 채널당 초당 5회 제한에 걸려도 라이브러리가 대기한다 |

---

## 작업 순서

1. `cogs/scheduler.py` — `AlertNotSent` 예외 + `send_alert()` 추출, `send_locations()`를 호출 형태로 축소
2. `cogs/scheduler.py` — `SchedulerCog.알림` 명령어 추가
3. `tests/test_scheduler.py` — 테스트 추가 (아래)
4. `README.md` / `CLAUDE.md` — 명령어 목록·데이터 흐름에 `/알림` 반영
5. 전체 테스트 통과 확인 (`pytest`)

`bot.py`는 수정 불필요 — `cogs.scheduler`가 이미 로드되고 `tree.sync()`가 새 명령어를 올린다.

## 테스트 계획

`tests/test_scheduler.py`에 추가. 기존 규칙대로 `Cog.알림.callback(cog, interaction)` 직접 호출,
`fake_redis` 픽스처와 `make_guild` 픽스처 사용.

| 케이스 | 기대 |
|--------|------|
| 채널 설정 + 위치 2건 | `channel.send` 1회 호출, 임베드 description에 두 줄, `alert:{guild}:message` 저장됨 |
| 채널 미설정 | `channel.send` 미호출, followup에 "`/채널설정`" 안내, ephemeral=True |
| `guild.get_channel()`이 `None` | `channel.send` 미호출, 안내 응답 |
| `channel.send`가 `discord.Forbidden` | 권한 안내 응답, Redis 참조 미저장 |
| 위치 0건 | "아직 위치를 등록한 사람이 없습니다." 임베드 전송 |
| 명령어 실행 후 `/위치` | 새로 보낸 메시지가 `edit()` 대상이 됨 (참조 갱신 확인) |
| `send_locations()` 회귀 | 한 길드가 `AlertNotSent`여도 다음 길드는 정상 전송 |
| 관리자가 아닌 사용자 | `channel.send` 미호출, "서버 관리자만" 안내, ephemeral=True |
| 명령어 페이로드 | `to_dict(tree)`에 `dm_permission=False`(guild_only), `default_member_permissions`에 `administrator` 비트(`8`), 옵션 없음 |

## 커밋 계획

```
refactor(scheduler): 길드 단위 알림 전송을 send_alert 함수로 분리
add(scheduler): 수동 알림 전송 /알림 명령어 추가
test(scheduler): /알림 명령어 테스트 추가
docs(global): /알림 명령어 문서 반영
```
