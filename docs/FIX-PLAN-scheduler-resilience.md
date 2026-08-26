# 개선 계획 — 스케줄러 장애 격리 · 관측성 · DM 가드

> 작성: 2026-08-26 / 대상: `cogs/scheduler.py`, `cogs/location.py`, `cogs/settings.py`
> 선행 문서: [`PROJECT.md`](./PROJECT.md) 11장 "현재 알려진 한계"

이 문서는 착수 전 합의용 계획서다. 세 건(P1/P2/P3)을 한 번에 처리한다.

## 배경

`PROJECT.md` 11장에서 정리한 7개 한계 중, 실제 서비스 중단으로 이어지는 항목은 1개(P1)이고
그 원인을 진단할 수단이 없다는 것이 2번째 항목(P2)이다. 나머지는 비용이 0에 가깝거나(P3)
현시점에 조기 최적화다.

---

## P1 — 알림 전송 실패가 전체 스케줄러를 중단시킨다

### 현재 코드

`cogs/scheduler.py:63-75`

```python
@tasks.loop(time=ALERT_TIMES)
async def send_locations(self):
    for guild in self.bot.guilds:
        channel_id = await redis_client.get_guild_channel(guild.id)
        if channel_id is None:
            continue
        channel = guild.get_channel(channel_id)
        if channel is None:
            continue

        locations = await redis_client.get_all_locations(guild.id)
        embed = _build_embed(guild, locations)
        message = await channel.send(embed=embed, allowed_mentions=...)   # ← 예외 무방비
        await redis_client.set_alert_message(guild.id, channel.id, message.id)
```

### 문제

길드 루프 전체가 하나의 코루틴이고 어떤 예외도 잡지 않는다. 따라서 **영향 범위가 두 단계로 커진다.**

| 단계 | 결과 | 확실성 |
|------|------|--------|
| 1단계 | 예외가 난 길드 **이후 순서의 모든 길드**가 이번 회차 알림을 못 받는다 | 확실 — 코드만 보면 자명 |
| 2단계 | `tasks.loop` 자체가 정지해 **재시작 전까지 모든 회차**가 멈춘다 | 높음 — 아래 참고 |

2단계 근거: `discord.ext.tasks.Loop`는 `reconnect=True`(기본값)일 때 내부 `_valid_exception`
목록에 있는 예외만 삼키고 재시도한다. 이 목록은 `OSError`, `discord.GatewayNotFound`,
`discord.ConnectionClosed`, `aiohttp.ClientError`, `asyncio.TimeoutError` 등 네트워크 계열이며,
`discord.Forbidden`이나 `redis.RedisError`는 포함되지 않는다. 목록에 없는 예외가 올라오면
루프는 로그를 남기고 종료한다.

> **검증 한계**: 이 저장소는 로컬에 discord.py가 설치돼 있지 않아(Docker로만 실행)
> 설치본 소스에서 `_valid_exception` 목록을 직접 확인하지 못했다. 다만 **1단계 영향만으로도
> 수정 근거는 충분하며**, 아래 수정안은 2단계 가정이 틀리더라도 올바르게 동작한다.

### 트리거 예시

- 봇이 알림 채널의 `Send Messages` 권한을 잃음 → `discord.Forbidden`
- 채널이 삭제됐지만 Redis에 ID가 남아 있음 → `discord.NotFound`
- Redis 일시 장애 → `redis.RedisError`

전부 **길드 하나의 설정 실수/사고가 전체 서비스를 끄는** 경로다.

### 수정안

길드 단위로 `try/except`를 감싸 실패를 격리하고, 예외를 로그로 남긴 뒤 다음 길드로 진행한다.

```python
for guild in self.bot.guilds:
    try:
        ...  # 기존 본문
    except Exception:
        log.exception("알림 전송 실패 (guild_id=%s)", guild.id)
        continue
```

- 광범위한 `except Exception`을 쓰는 이유: 이 루프의 목적은 **어떤 이유로든 한 길드가
  전체를 막지 않게** 하는 것이다. 예외 종류를 좁히면 예상 못 한 예외에서 다시 같은 문제가 난다.
- `log.exception()`으로 스택트레이스를 남겨 P2의 진단 요구를 동시에 만족시킨다.
- `asyncio.CancelledError`는 `BaseException`이라 `except Exception`에 걸리지 않으므로
  `cog_unload()`의 `cancel()` 동작은 영향받지 않는다.

`reset_locations()`도 같은 이유로 감싼다. 여기서 예외가 나면 초기화가 안 된 채
루프가 죽어 다음 날부터 전날 위치가 계속 표시된다.

---

## P2 — 무음 실패 (관측성)

### 현재 상태

`logging` 호출이 `bot.py:28`의 `on_ready` 한 곳뿐이다. 다음 경로는 전부 조용히 넘어간다.

| 위치 | 상황 | 현재 |
|------|------|------|
| `scheduler.py:66` | 길드에 알림 채널 미설정 | `continue` |
| `scheduler.py:69` | `guild.get_channel()` 캐시 미스 | `continue` |
| `scheduler.py:35` | `update_alert_message` — 채널 없음 | `return` |
| `scheduler.py:40` | `fetch_message` NotFound/Forbidden | `return` |

"알림이 안 왔다"는 신고를 받아도 위 네 가지 중 무엇인지 구분할 방법이 없다.

### 수정안

각 모듈에 `log = logging.getLogger(__name__)`을 두고 레벨을 구분해 기록한다.

| 레벨 | 대상 | 이유 |
|------|------|------|
| `debug` | 채널 미설정 skip | 정상적인 상태다(설정 전 길드). 매 회차 로그를 더럽히면 안 된다. |
| `warning` | 채널 캐시 미스, `fetch_message` 실패, 알림 메시지 채널 소실 | 설정은 됐는데 동작하지 않는 상태 — 조치가 필요하다. |
| `exception` | 길드별 전송 실패 (P1) | 원인 진단에 스택트레이스가 필요하다. |
| `info` | 알림 전송 성공 요약 | 정상 동작 확인용. 길드당 1줄. |

로그에 사용자 입력값(위치 문자열)이나 토큰은 넣지 않는다 — `PROJECT.md` 9장 보안 체크포인트.
식별자는 `guild_id` / `channel_id` / `message_id`만 남긴다.

---

## P3 — DM 컨텍스트 가드

### 현재 코드

`cogs/location.py:17`

```python
await redis_client.set_location(interaction.guild_id, interaction.user.id, 위치)
```

DM에서 호출되면 `interaction.guild_id`가 `None`이라 `location:None:{user_id}` 키가 만들어진다.
바로 아래 `update_alert_message` 호출부에는 `if interaction.guild is not None` 가드가 있는데
저장 경로에는 없어서 방어가 반쪽이다.

`cogs/settings.py:16`의 `채널설정`도 동일하게 `guild:None:channel`이 생길 수 있다.

### 영향

낮다. 생성된 `location:None:*` 키는 자정 초기화의 `location:*` 패턴에 걸려 함께 지워지고,
어떤 길드의 알림에도 나타나지 않는다. 다만 의미 없는 키가 쌓이고 의도가 코드에 드러나지 않는다.

### 수정안

두 명령어에 `@app_commands.guild_only()`를 붙인다. Discord 클라이언트 단에서 DM 노출이
차단되고, 우회 호출 시에도 discord.py가 거부한다. 각 1줄이며 런타임 분기가 늘지 않는다.

`location.py`의 `if interaction.guild is not None` 가드는 **유지한다.** `guild_only()`가
있어도 타입 상 `Optional`이며, 방어를 걷어낼 이유가 없다.

---

## 변경 파일 요약

| 파일 | 변경 |
|------|------|
| `cogs/scheduler.py` | 로거 추가, `send_locations` 길드별 try/except, `reset_locations` try/except, 각 skip 지점 로깅 |
| `cogs/location.py` | `@app_commands.guild_only()` 추가 |
| `cogs/settings.py` | `@app_commands.guild_only()` 추가 |

`bot.py`의 `logging.basicConfig(level=logging.INFO)`는 그대로 둔다 — 추가 설정 없이
새 로거들이 그대로 출력된다.

## 검증 방법

로컬에 Python 의존성이 없고 테스트 스위트도 없으므로, 이번 변경의 검증은 다음 범위로 한정한다.

1. `python -m py_compile`로 문법 검사 — **의존성 설치 없이 가능**
2. 변경 후 코드 리뷰로 로직 확인
3. 실동작 확인은 `docker compose up --build` 필요 (Discord 토큰이 있는 환경)

3번은 이 작업 범위 밖이다. 커밋 후 실환경에서 확인해야 한다.

## 커밋 계획

`PROJECT.md` 10장 컨벤션에 따라 3개로 나눈다.

```
fix(scheduler): 길드별 알림 전송 실패 격리와 실패 지점 로깅 추가
fix(global): 위치·채널설정 명령어에 guild_only 가드 추가
docs(global): 프로젝트 정리 문서와 스케줄러 개선 계획 추가
```

> P1(장애 격리)과 P2(로깅)를 별도 커밋으로 나누려 했으나, `send_locations()`에서 두 변경이
> 같은 블록에 섞여 라인 단위 스테이징 없이는 분리가 불가능하다. "실패를 격리하고 드러낸다"는
> 하나의 논리 단위로 묶는다.

## 후속 (이번 범위 아님)

- `redis_client`(fakeredis) / `config._parse_alert_times` 테스트 추가
- `fetch_channel()` 폴백 — P2 로그로 캐시 미스가 실제 관측된 뒤 판단
- `get_all_locations` MGET/HASH 전환 — 현 규모에서는 조기 최적화
