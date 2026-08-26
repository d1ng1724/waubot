# waubot 프로젝트 정리 문서

> 정리 기준: 2026-08-26 / 대상: 현재 `main` 워킹 트리

## 1. 개요

**waubot**은 Discord 슬래시 명령어 기반의 "님 어디임?" 봇이다.
서버 구성원이 `/위치` 명령어로 자신의 현재 위치를 등록하면, 매일 정해진 시각에
지정된 채널로 전체 구성원의 위치 목록을 임베드로 알려준다.

핵심 특징은 다음 세 가지다.

| 특징 | 설명 |
|------|------|
| **Redis 단일 저장소** | RDB/ORM 없이 Redis STRING 키만 사용한다. 스키마 마이그레이션 부담이 없다. |
| **자정 자동 초기화** | 위치 데이터는 하루짜리다. 매일 00:00 KST에 전부 삭제된다. |
| **알림 메시지 in-place 갱신** | 알림 발송 후 위치가 바뀌면 새 메시지를 보내지 않고 기존 임베드를 수정한다. |

멀티 길드(여러 Discord 서버)를 동시에 지원하며, 모든 Redis 키에 `guild_id`가 포함되어
서버 간 데이터가 섞이지 않는다.

## 2. 기술 스택

| 항목 | 내용 |
|------|------|
| 언어 | Python 3.12 |
| Discord | `discord.py >= 2.4` (app_commands / Cog / tasks.loop) |
| 저장소 | `redis >= 5.0` (`redis.asyncio`, `decode_responses=True`) |
| 설정 | `python-dotenv >= 1.0` |
| 시간대 | `zoneinfo` + `tzdata >= 2024.1` (slim 이미지에 tz DB가 없어 필수) |
| 배포 | Docker (`python:3.12-slim`) + docker compose (bot + redis) |

## 3. 디렉터리 구조

```
waubot/
├── bot.py               # 엔트리포인트. WauBot 정의, cog 로드, tree.sync()
├── config.py            # 환경변수 로드 — 모든 설정값의 단일 진입점
├── redis_client.py      # 비동기 Redis 헬퍼 (키 생성 + set/get/clear)
├── cogs/
│   ├── location.py      # /위치 슬래시 명령어
│   ├── settings.py      # /채널설정 슬래시 명령어 (manage_guild 권한)
│   └── scheduler.py     # 정기 알림 + 자정 초기화 + 알림 메시지 갱신 + /알림 (administrator)
├── requirements.txt
├── requirements-dev.txt # pytest / pytest-asyncio / fakeredis
├── pytest.ini
├── tests/               # pytest 스위트 (fakeredis + unittest.mock)
├── Dockerfile           # 비루트(appuser) 실행
├── docker-compose.yml   # redis healthcheck + 볼륨 영속화
├── .env.example
├── .gitattributes       # 줄바꿈 LF 고정 (core.autocrlf 무시)
├── CLAUDE.md            # AI 코딩 에이전트용 프로젝트 규칙
└── docs/
    └── PROJECT.md       # (이 문서)
```

### 모듈별 책임

- **`bot.py`** — `commands.Bot` 상속. `setup_hook()`에서 3개 cog를 로드하고 `tree.sync()`로
  슬래시 명령어를 전역 동기화한다. `command_prefix`는 멘션이지만 실제 prefix 명령어는 없다.
- **`config.py`** — `DISCORD_TOKEN`만 `os.environ[...]`으로 읽어 **미설정 시 즉시 KeyError로 실패**시키고,
  나머지는 기본값을 갖는다. `ALERT_TIMES`는 `_parse_alert_times()`가 `"09:00,18:00"` 형태를
  `[(9, 0), (18, 0)]`로 파싱한다.
- **`redis_client.py`** — 모듈 로드 시점에 커넥션 풀(`client`)을 하나 만들고,
  키 포맷 함수(`_key`, `_channel_key`, `_alert_message_key`)와 도메인별 CRUD를 노출한다.
  키를 만드는 곳이 이 파일 하나로 고정되어 있다.
- **`cogs/scheduler.py`** — 임베드 렌더링(`_build_embed`)과 알림 갱신(`update_alert_message`)이
  모듈 레벨 함수로 노출되어 있어 `location.py`가 이를 직접 호출한다.

## 4. 데이터 흐름

### 4-1. 최초 설정 (서버당 1회, 필수)

```
관리자: /채널설정 #알림채널
  └─ SettingsCog.채널설정()
       └─ redis_client.set_guild_channel(guild_id, channel_id)
            └─ SET guild:{guild_id}:channel = {channel_id}
```

이 설정이 없으면 `send_locations()`가 해당 길드를 **조용히 건너뛴다.** 배포 후 반드시 실행해야 한다.

### 4-2. 위치 등록

```
사용자: /위치 도서실
  └─ LocationCog.위치()
       ├─ redis_client.set_location()  →  SET location:{guild_id}:{user_id} = "도서실"
       ├─ ephemeral 응답 "✅ 위치를 '도서실'로 저장했습니다."
       └─ scheduler.update_alert_message(guild)   ← 이미 발송된 알림이 있으면 그 자리에서 수정
```

### 4-3. 정기 알림 (`ALERT_TIMES`마다, 기본 09:00 KST)

```
SchedulerCog.send_locations()   # tasks.loop(time=[...])
  └─ for guild in bot.guilds:        # 길드 단위 try — 하나가 실패해도 나머지는 계속
       └─ send_alert(guild)
            ├─ get_guild_channel()      → 없으면 AlertNotSent (정상 스킵)
            ├─ guild.get_channel()      → 캐시에 없으면 AlertNotSent
            ├─ get_all_locations()      → SCAN location:{guild_id}:*
            ├─ channel.send(embed, allowed_mentions=none)
            └─ set_alert_message()      → SET alert:{guild_id}:message = "{channel_id}:{message_id}"
```

`AlertNotSent`는 "보낼 조건이 아님" 전용 예외다. `discord.Forbidden`·`RedisError` 같은 실제 장애는
그대로 올라가 루프의 `except Exception`(정기 알림) 또는 `on_app_command_error`(`/알림`)가 처리한다.

### 4-3b. 수동 알림 (`/알림`, 서버 관리자)

```
관리자: /알림
  └─ SchedulerCog.알림()
       ├─ interaction.user.guild_permissions.administrator → 아니면 거절 (ephemeral)
       ├─ response.defer(ephemeral=True)
       ├─ send_alert(guild)              ← 4-3과 완전히 동일한 경로
       └─ followup.send("✅ 알림을 보냈습니다. {jump_url}", ephemeral=True)
```

`set_alert_message()`가 덮어써지므로 이후 `/위치`는 **수동으로 보낸 메시지**를 수정한다.
직전 알림 메시지는 그 시점 상태로 남는다(정기 알림끼리도 같은 규칙).

### 4-4. 알림 메시지 갱신 (알림 발송 이후의 `/위치` 입력)

```
update_alert_message(guild)
  ├─ get_alert_message()        → 없으면 return (알림 전이면 아무 일도 안 함)
  ├─ guild.get_channel()        → None이면 return
  ├─ channel.fetch_message()    → NotFound / Forbidden이면 조용히 return
  └─ message.edit(embed=최신 목록, allowed_mentions=none)
```

즉 **하루에 생성되는 알림 메시지는 `ALERT_TIMES` 개수 + `/알림` 호출 횟수**이고, 그 사이의 변경은 편집으로 반영된다.

### 4-5. 자정 초기화 (00:00 KST)

```
SchedulerCog.reset_locations()
  ├─ clear_all_locations()    → SCAN location:*  →  DELETE
  └─ clear_alert_messages()   → SCAN alert:*     →  DELETE
```

`guild:*:channel`(채널 설정)은 **삭제되지 않는다.** 영구 데이터와 일회성 데이터를
prefix로 분리한 설계다.

## 5. Redis 키 규칙

| 키 | 타입 | 값 | 수명 |
|----|------|----|------|
| `location:{guild_id}:{user_id}` | STRING | 위치 문자열 (예: `도서실`) | 자정 초기화 |
| `alert:{guild_id}:message` | STRING | `{channel_id}:{message_id}` | 자정 초기화 |
| `guild:{guild_id}:channel` | STRING | 채널 ID | **영구** |

규칙:

- 형식은 `{도메인}:{guild_id}:{서브키}`로 통일한다.
- **`KEYS` 명령은 금지.** 항상 `scan_iter(match=...)`로 순회한다
  (`get_all_locations`, `clear_all_locations`, `clear_alert_messages` 모두 준수).
- 자정 초기화 대상은 `location:*`, `alert:*`뿐이다. 새 도메인을 추가할 때 영구 데이터라면
  반드시 별도 prefix를 쓰고 초기화 대상에서 제외한다.

## 6. 슬래시 명령어

| 명령어 | 파라미터 | 권한 | 응답 |
|--------|----------|------|------|
| `/위치` | `위치: Range[str, 1, 50]` — 현재 있는 곳 | 전원 | ephemeral |
| `/채널설정` | `채널: TextChannel` | `manage_guild` | ephemeral (봇 전송 권한 미달 시 거절) |
| `/알림` | 없음 | `administrator` (데코레이터 + 런타임 재검사) | ephemeral (전송한 메시지 링크) |

설계 규칙 (신규 명령어 추가 시 준수):

- 명령어명은 **한글 단어 하나**.
- 파라미터 설명은 `@app_commands.describe`로 붙인다.
- 개인 확인·에러는 `ephemeral=True`, 채널 공지는 `discord.Embed`.
- 권한 제한은 `@app_commands.default_permissions(...)`로 선언한다.
- `guild_id`가 `None`인 DM 케이스를 항상 고려한다.
- 사용자 입력을 채널에 출력할 때는 **두 가지를 모두** 적용한다.
  `allowed_mentions=discord.AllowedMentions.none()`으로 멘션을 막고,
  `_sanitize()`(개행·연속 공백 접기 + `discord.utils.escape_markdown()`)로 마크다운을 막는다.
  전자만으로는 볼드·개행을 이용한 **다른 사람 줄 위조**를 막지 못한다.
- 채널에 누적 출력되는 입력값은 `app_commands.Range`로 길이를 제한한다.
  임베드 `description` 상한이 4096자라 제한이 없으면 한 명이 길드 전체 알림을 막을 수 있다.
- 3초를 넘길 수 있는 작업은 `interaction.response.defer()` 후 `followup.send()`.

## 7. 환경변수

| 변수 | 필수 | 기본값 | 설명 |
|------|------|--------|------|
| `DISCORD_TOKEN` | ✅ | — | Discord 봇 토큰. 없으면 기동 즉시 실패한다. |
| `REDIS_HOST` | — | `localhost` | Docker compose 환경에서는 `redis` |
| `REDIS_PORT` | — | `6379` | |
| `REDIS_DB` | — | `0` | |
| `ALERT_TIMES` | — | `09:00` | `HH:MM` 콤마 구분. 예: `09:00,18:00` |
| `TIMEZONE` | — | `Asia/Seoul` | 모든 `ALERT_TIMES`와 자정 초기화에 공통 적용 |

`.env.example`을 복사해 `.env`를 만든다. `.env`는 `.gitignore`에 있으며 절대 커밋하지 않는다.

> 알림 채널은 환경변수가 **아니다.** 길드별로 `/채널설정`을 통해 Redis에 저장한다.

## 8. 실행 방법

### 로컬 개발

```bash
pip install -r requirements.txt
cp .env.example .env        # DISCORD_TOKEN 채우고 REDIS_HOST=localhost 로 변경
python bot.py               # 로컬 Redis가 떠 있어야 함
```

### Docker

```bash
docker compose up --build       # 봇 + Redis 동시 실행
docker compose up -d --build    # 백그라운드
docker compose logs -f bot      # 로그 확인
```

compose 구성 포인트:

- `redis`는 `redis-data` 볼륨으로 영속화하고 `redis-cli ping` healthcheck를 건다.
- `bot`은 `depends_on: condition: service_healthy`로 Redis 준비 후 기동한다.
- `bot`은 `restart: unless-stopped`.
- Redis에 `ports` 매핑이 **없다** — 호스트로 노출되지 않는다. 의도된 설정이므로 유지한다.

### 테스트

```bash
pip install -r requirements-dev.txt   # dev 의존성 (pytest / pytest-asyncio / fakeredis)
pytest                                # 전체
pytest tests/test_scheduler.py        # 파일 단위
pytest -k 인젝션                       # 이름으로 선택
```

| 파일 | 다루는 것 |
|------|-----------|
| `tests/conftest.py` | `fake_redis`(fakeredis로 `redis_client.client` 교체), `make_guild`, `member` 픽스처 |
| `tests/test_config.py` | `_parse_alert_times` 형식·범위·빈 값 검증 |
| `tests/test_redis_client.py` | 키 격리, 정렬, 순회 중 삭제 방어, 자정 초기화 범위, stale alert 키 |
| `tests/test_scheduler.py` | `_sanitize` 인젝션 차단, 임베드 길이 예산, 알림 갱신 실패 내성, 길드별 실패 격리, `/알림` 관리자 검사·전송 경로 |
| `tests/test_location.py` | `/위치` 저장·ephemeral 응답·알림 갱신 호출, 길이 제한 페이로드 |
| `tests/test_settings.py` | `/채널설정` 권한 검증 분기, 권한 선언 |

외부 의존(Redis·Discord)은 전부 대체되므로 네트워크나 토큰 없이 돌아간다.
`pytest.ini`가 `asyncio_mode = auto`를 켜 두어 async 테스트에 마커가 필요 없다.

## 9. 보안 체크포인트

명령어·스케줄러를 변경할 때마다 확인한다.

- [ ] 토큰·시크릿이 코드에 직접 박혀 있지 않은가 (반드시 `config.py` 경유)
- [ ] 사용자 입력이 멘션·마크다운 인젝션 없이 출력되는가 (`AllowedMentions.none()` + `_sanitize()`)
- [ ] 길드 관리 기능에 권한 검증이 있는가 (`default_permissions`)
- [ ] Redis 포트가 외부에 불필요하게 노출되어 있지 않은가
- [ ] `Dockerfile`이 비루트(`appuser`)로 실행되는가
- [ ] 로그에 토큰·사용자 민감정보가 남지 않는가

빠른 검증 명령:

```bash
grep -rn "DISCORD_TOKEN\s*=\s*[\"']" --include="*.py"
grep -rn "redis://.*:.*@" --include="*.py"
git ls-files | grep -x ".env"     # 결과가 나오면 즉시 조치
```

## 10. 커밋 컨벤션

형식: `type(scope): description`

- **type**: `add` / `update` / `fix` / `refactor` / `ci/cd` / `docs` / `test` / `merge`
- **description**: 한국어, 마침표 없이, 종결형(`~합니다`) 지양
- 제목 한 줄만 사용하고 본문은 쓰지 않는다

| Scope | 대상 |
|-------|------|
| `location` | `cogs/location.py` |
| `scheduler` | `cogs/scheduler.py` |
| `settings` | `cogs/settings.py` |
| `redis` | `redis_client.py` |
| `config` | `config.py`, `.env.example` |
| `bot` | `bot.py` |
| `docker` | `Dockerfile`, `docker-compose.yml`, `.dockerignore` |
| `global` | 여러 영역에 걸친 변경 |
| `ci/cd` | 빌드·배포 파이프라인 |

## 11. 현재 알려진 한계 / 개선 여지

버그 리포트가 아니라 확장 시 고려할 지점 목록이다.

1. **`get_all_locations`의 N+1** — SCAN으로 키를 순회하며 키마다 `GET`을 호출한다.
   인원이 커지면 `MGET`이나 HASH 자료구조로 바꿀 여지가 있다. 현 규모에서는 조기 최적화다.
2. **`guild.get_channel()`은 캐시 조회** — 캐시에 없으면 알림이 스킵된다. 경고 로그는
   남지만 `fetch_channel()` 폴백은 없다. 로그로 실제 캐시 미스가 관측된 뒤 판단한다.
3. **`reset_locations`는 전역 삭제** — `location:*` 전체를 지운다. 같은 Redis DB를
   다른 용도와 공유하지 않는다는 전제가 깔려 있다.
4. **`send_locations`의 순차 전송** — 길드를 순차로 돌며 전송한다. 길드 수가 늘면
   회차 하나가 길어진다. 현 규모에서는 문제되지 않는다.
5. **`members` 인텐트 미사용** — `Intents.default()`에 `members`가 없어
   `guild.get_member()`가 대개 `None`을 반환하고, 임베드는 닉네임 대신 `<@id>` 멘션으로
   렌더링된다. 임베드 안 멘션은 알림을 울리지 않으므로 동작상 문제는 없다.
   닉네임으로 표시하려면 Discord 개발자 포털에서 특권 인텐트를 켜야 한다.
6. **`tree.sync()`가 매 기동마다 호출된다** — 재시작이 잦으면 rate limit 대상이다.

### 해결된 항목

| 항목 | 조치 |
|------|------|
| DM에서 `location:None:*` 키 생성 | `@app_commands.guild_only()` 가드 |
| 무음 실패 (관측성 부족) | 스킵·실패 지점별 로깅 + 길드 단위 예외 격리 |
| `ALERT_TIMES` 파싱 검증 없음 | 형식·범위 검증 후 명확한 메시지로 기동 실패 |
| 위치·닉네임 마크다운/개행 인젝션 | `_sanitize()` — 자르기 후 `escape_markdown()` |
| 임베드 4096자 초과로 알림 전송 실패 | 입력 50자 제한 + description 4000자 예산 |
| READY 이전 알림 회차 유실 | `before_loop` + `wait_until_ready()` |
| 명령어 예외 시 사용자 무응답 | `@bot.tree.error` 전역 핸들러 |
| 채널 변경 후 옛 채널 메시지를 갱신 | `set_guild_channel()`에서 stale alert 키 제거 |
| SCAN 중 삭제된 키가 `None`으로 출력 | `get_all_locations()`에서 `None` 스킵 + 정렬 고정 |
| 종료 시 Redis 커넥션 미정리 | `WauBot.close()`에서 `aclose()` |
| 테스트 부재 | pytest 스위트 추가 (fakeredis + unittest.mock) |

## 12. 참고

- 프로젝트 규칙 원본: [`CLAUDE.md`](../CLAUDE.md)
- 스킬·에이전트 정의: `.claude/skills/`, `.claude/agents/`
- 멀티 길드 설계 스펙: `.claude/skills/planning/spec-multi-guild.md`
