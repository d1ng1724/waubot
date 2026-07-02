---
name: docker
description: Dockerfile/docker-compose 작성 가이드 — Python 의존성 레이어 캐싱, 비루트 실행, Redis 서비스 연동(healthcheck/볼륨 영속화).
---

# Docker Guide

waubot은 디스코드 봇 컨테이너 + Redis 컨테이너 두 개를 `docker-compose`로 함께 띄운다. 실제 구성은 저장소 루트의 `Dockerfile`, `docker-compose.yml`을 그대로 따른다 — 아래는 그 패턴을 새 서비스를 추가할 때도 동일하게 적용하기 위한 설명이다.

## Dockerfile (Python)

```dockerfile
FROM python:3.12-slim

WORKDIR /app

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

RUN adduser --disabled-password --no-create-home appuser
USER appuser

CMD ["python", "bot.py"]
```

### 레이어 캐싱 규칙

- `requirements.txt`를 먼저 복사하고 `pip install`을 실행한 뒤에 소스 코드를 복사한다 — 소스만 바뀌었을 때 의존성 재설치를 건너뛰기 위함
- 소스 변경보다 의존성 변경이 훨씬 드물다는 전제 — `COPY . .`를 의존성 설치 전에 두지 않는다

### 보안

- `python:3.12-slim`처럼 구체적인 버전 태그 사용 (`latest` 금지)
- 비루트 사용자로 실행: `RUN adduser ... && USER appuser`
- `.env`는 `.dockerignore`에 포함시켜 이미지에 토큰이 들어가지 않게 한다

## docker-compose.yml (bot + redis)

```yaml
services:
  redis:
    image: redis:7-alpine
    volumes:
      - redis-data:/data
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      retries: 5

  bot:
    build: .
    env_file: .env
    environment:
      REDIS_HOST: redis
    depends_on:
      redis:
        condition: service_healthy
    restart: unless-stopped

volumes:
  redis-data:
```

핵심 포인트:

- `bot`은 `redis`가 `service_healthy` 상태가 될 때까지 기다린다 (`depends_on.condition`)
- 컨테이너 네트워크 안에서는 `REDIS_HOST=redis`(서비스명)로 접근 — `.env`의 로컬 개발용 값(`localhost`)을 docker-compose의 `environment`로 덮어써서 분리
- Redis 데이터는 `redis-data` 볼륨으로 영속화하되, 호스트에 포트를 열지 않는다 (외부 접근이 꼭 필요한 경우가 아니면 `ports`를 추가하지 않음 — `security-checklist` 참고)
- 새 서비스를 추가할 때도 이 패턴(healthcheck → depends_on → 컨테이너 내부 DNS로 통신)을 그대로 따른다

## .dockerignore

```
.git
.env
__pycache__/
*.pyc
.venv/
```
