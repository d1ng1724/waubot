# Commit Scope Selection Guide

## 우선순위 규칙

**기능 영역 > 전역(module-level)**

항상 구체적인 기능 영역을 scope로 사용한다. 여러 영역에 걸친 변경이거나 프로젝트 전체에 영향을 줄 때만 module-level scope로 대체한다.

## waubot의 기능 영역 (Scope 목록)

| Scope        | 대상 파일/영역                                  |
|--------------|--------------------------------------------------|
| `location`   | `cogs/location.py` — `/위치` 명령어              |
| `scheduler`  | `cogs/scheduler.py` — 정기 알림, 자정 초기화 루프 |
| `redis`      | `redis_client.py` — 키 스킴, get/set/clear 헬퍼   |
| `config`     | `config.py`, `.env.example` — 환경변수            |
| `bot`        | `bot.py` — 봇 초기화, cog 로드, 명령 동기화        |
| `docker`     | `Dockerfile`, `docker-compose.yml`, `.dockerignore` |

## Scope는 런타임에 변경 파일로 확인

하드코딩된 목록을 맹신하지 말고, 항상 다음으로 실제 범위를 확인한다:

1. `git diff --name-only` — 변경된 파일 경로 확인
2. 위 표에서 해당 파일이 속한 영역 매칭
3. 새로운 영역(예: 새 cog 추가)이 생기면 표에 없어도 파일/디렉토리명 기반으로 합리적인 scope를 추론

## 전역(module-level) Scope

| Scope    | 사용 시점                                  |
|----------|---------------------------------------------|
| `global` | 여러 기능 영역에 동시에 영향을 주는 변경    |
| `ci/cd`  | 빌드/배포 파이프라인 변경                   |

## 예시

| 지양 | 권장 | 이유 |
|------|------|------|
| `fix(bot): 알림 안 가는 버그 수정` | `fix(scheduler): 알림 안 가는 버그 수정` | 실제 변경은 scheduler 영역 |
| `update(misc): redis 코드 수정` | `update(redis): 키 스캔 로직 수정` | redis_client.py 변경 |
| `add(bot): 위치 삭제 명령어 추가` | `add(location): 위치 삭제 명령어 추가` | location 기능 확장 |

## 전역 사용 예

```
refactor(global): 에러 처리 구조 개선
update(ci/cd): GitHub Actions 워크플로우 추가
```
