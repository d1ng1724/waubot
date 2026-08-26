# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## 프로젝트 개요

waubot은 Discord 슬래시 명령어 봇으로, 사용자의 현재 위치를 저장하고 매일 정해진 시각에 채널로 알림을 보낸다. 데이터는 Redis(STRING)에만 저장하며, 자정에 자동 초기화된다.

## 실행 명령

### 로컬 개발

```bash
# 의존성 설치
pip install -r requirements.txt

# 봇 실행 (로컬 Redis 필요)
python bot.py
```

### Docker

```bash
# 봇 + Redis 동시 실행
docker compose up --build

# 백그라운드 실행
docker compose up -d --build

# 로그 확인
docker compose logs -f bot
```

### 테스트

```bash
pip install -r requirements-dev.txt                                # dev 의존성
pytest                                                             # 전체
pytest tests/test_redis_client.py                                  # 파일 단위
pytest tests/test_redis_client.py -k 정렬                           # 이름으로 선택
```

작성 규칙:

- Redis 의존 코드는 `fake_redis` 픽스처로 격리한다 — `redis_client.client`를 `fakeredis`로 교체하므로 cog까지 함께 격리된다
- discord.py 객체는 `unittest.mock`으로 스텁 처리하고, 길드는 `make_guild` 픽스처를 쓴다 (`get_member`가 기본 `None` — members 인텐트 없는 운영 상황과 동일)
- 슬래시 명령어는 `Cog.명령어.callback(cog, interaction, ...)`, `tasks.loop`는 `Cog.루프.coro(cog)`로 직접 호출한다
- 명령어 옵션 제약은 내부 속성이 아니라 `to_dict(tree)` 페이로드로 검증한다 (`Range[str]`은 `min_value`에 저장되지만 `min_length`로 전송된다)
- `tests/conftest.py`가 `DISCORD_TOKEN`을 먼저 채우므로 개발자의 `.env` 유무와 무관하게 돌아간다

### 보안 검증

```bash
grep -rn "DISCORD_TOKEN\s*=\s*[\"']" --include="*.py"
grep -rn "redis://.*:.*@" --include="*.py"
git ls-files | grep -x ".env"   # 결과 있으면 즉시 조치
```

## 아키텍처

```
bot.py                  # WauBot 초기화, cog 로드, 전역 명령어 동기화(tree.sync)
config.py               # 환경변수 로드 (dotenv) — 모든 설정값의 단일 진입점
redis_client.py         # 비동기 Redis 헬퍼 (set/get/clear)
.gitattributes          # 줄바꿈 LF 고정 (로컬 core.autocrlf 설정을 무시)
cogs/
  location.py           # /위치 슬래시 명령어 (Cog)
  scheduler.py          # 정기 알림(send_locations) + 자정 초기화(reset_locations) tasks.loop + /알림 수동 전송
  settings.py           # /채널설정 슬래시 명령어 (Cog) — 길드별 알림 채널 지정
```

**데이터 흐름**:
1. 사용자가 `/위치 도서실` 입력 → `LocationCog.위치()` → `redis_client.set_location()` → Redis `location:{guild_id}:{user_id}` 키에 저장
2. 서버 관리자가 `/채널설정 #채널` 입력 → `SettingsCog.채널설정()` → `redis_client.set_guild_channel()` → Redis `guild:{guild_id}:channel` 키에 저장 (알림을 받으려면 길드마다 최초 1회 필수)
3. 매일 `ALERT_TIMES`에 지정된 시각마다(기본 09:00 KST, 콤마로 여러 시각 지정 가능) → `SchedulerCog.send_locations()` → 길드별로 `redis_client.get_guild_channel()`로 알림 채널 조회(미설정 시 스킵) → `redis_client.get_all_locations()` → Discord 임베드로 알림 전송 → 전송된 메시지를 `redis_client.set_alert_message()`로 Redis `alert:{guild_id}:message`에 기록
4. 이후 같은 날 다시 `/위치`가 입력되면 → `LocationCog.위치()`가 `cogs.scheduler.update_alert_message()`를 호출 → `alert:{guild_id}:message`에 기록된 메시지를 최신 `get_all_locations()` 결과로 `edit()` (알림을 새로 보내지 않고 기존 메시지를 그 자리에서 갱신)
5. 서버 관리자가 `/알림` 입력 → `SchedulerCog.알림()` → 3번과 같은 `send_alert()`를 즉시 호출 (정기 알림과 동일한 임베드·동일한 `alert:{guild_id}:message` 갱신)
6. 매일 자정(00:00 KST) → `SchedulerCog.reset_locations()` → `redis_client.clear_all_locations()` + `redis_client.clear_alert_messages()` → `location:*`, `alert:*` 키 일괄 삭제 (`guild:*:channel` 설정은 유지됨)

**멀티 길드 지원**: 키에 `guild_id`를 포함(`location:{guild_id}:{user_id}`)해 여러 서버의 데이터가 섞이지 않는다.

## Redis 키 규칙

- 형식: `{도메인}:{guild_id}:{user_id}` (길드 단위 데이터는 `{도메인}:{guild_id}:{서브키}` 형태도 허용, 예: `guild:{guild_id}:channel`, `alert:{guild_id}:message`)
- 현재 도메인: `location`(자정 초기화 대상), `alert`(발송된 알림 메시지 참조, 자정 초기화 대상), `guild`(채널 설정, 영구 유지)
- `KEYS` 사용 금지 — 항상 `scan_iter(match=...)`로 패턴 조회
- 자정 초기화는 `location:*`, `alert:*`만 대상으로 한다 — `guild:*` 등 영구 데이터는 별도 prefix로 분리해 초기화에서 제외한다

## 환경변수

| 변수 | 필수 | 기본값 | 설명 |
|------|------|--------|------|
| `DISCORD_TOKEN` | ✅ | — | Discord 봇 토큰 |
| `REDIS_HOST` | — | `localhost` | Redis 호스트 (Docker: `redis`) |
| `REDIS_PORT` | — | `6379` | Redis 포트 |
| `REDIS_DB` | — | `0` | Redis DB 번호 |
| `ALERT_TIMES` | — | `09:00` | 알림 시각(들), `HH:MM` 콤마 구분 (예: `09:00,18:00`). 형식·범위를 검증하며 잘못되면 기동 실패 |
| `TIMEZONE` | — | `Asia/Seoul` | 시간대 (모든 `ALERT_TIMES`에 공통 적용) |

`.env.example`을 복사해 `.env`를 만든다. `.env`는 커밋하지 않는다.

알림 채널은 환경변수가 아니라 길드별로 `/채널설정` 슬래시 명령어(`manage_guild` 권한 필요)를 통해 Redis에 저장한다. 배포 후 서버마다 최초 1회 실행하지 않으면 `send_locations()`가 해당 길드를 건너뛴다.

## 슬래시 명령어 설계 규칙

- 명령어명은 한글 단어 하나 (`/위치`)
- 관리자 전용 명령어는 `@app_commands.default_permissions(...)`만으로 끝내지 말 것 — 서버 설정 > 연동에서
  뒤집을 수 있으므로 본문에서 `interaction.user.guild_permissions`를 다시 확인한다 (`/알림` 참고)
- 파라미터는 `@app_commands.describe`로 설명 추가
- 개인 확인/에러 → `ephemeral=True`, 채널 알림 → `discord.Embed`
- guild_id가 `None`인 DM 케이스를 항상 고려
- 사용자 입력을 채널에 출력할 때는 **둘 다** 적용한다 — `allowed_mentions=discord.AllowedMentions.none()`(멘션)과
  `cogs.scheduler._sanitize()`(개행·연속 공백 접기 + `discord.utils.escape_markdown()`, 마크다운).
  전자만으로는 볼드·개행을 이용한 다른 사람 줄 위조를 막지 못한다
- 채널에 누적 출력되는 입력값은 `app_commands.Range`로 길이를 제한한다 (임베드 `description` 상한 4096자)
- 3초 초과 작업은 `interaction.response.defer()` 후 `followup.send()`

## 커밋 컨벤션

형식: `type(scope): description`

- **type**: `add` / `update` / `fix` / `refactor` / `ci/cd` / `docs` / `test` / `merge`
- **description**: 한국어, 마침표 없이, 종결형(`~합니다`, `~했습니다`) 지양
- 제목 한 줄만 (본문 없음)

**scope 목록**:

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
| `ci/cd` | 빌드/배포 파이프라인 |

## 보안 체크포인트

명령어/스케줄러 변경 시 확인:
- 토큰·시크릿이 코드에 직접 박혀있지 않은가 (`config.py`를 통해서만 로드)
- 사용자 입력값이 멘션·마크다운 인젝션 없이 출력되는가 (`AllowedMentions.none()` + `_sanitize()`)
- Redis 포트가 외부에 불필요하게 노출되어 있지 않은가 (현재 docker-compose에서 `ports` 없음)
- `Dockerfile`이 비루트 사용자(`appuser`)로 실행되는가
