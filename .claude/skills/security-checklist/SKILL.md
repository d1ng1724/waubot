---
name: security-checklist
description: 보안 취약점 검증 — 토큰/시크릿 하드코딩, 멘션·마크다운 인젝션, 길드 권한 검증, 민감정보 로깅. 명령어/스케줄러 변경 시 실행.
---

# Security Checklist

## 1. 토큰/시크릿 하드코딩

- [ ] `DISCORD_TOKEN`, Redis 접속 정보가 코드에 직접 박혀있지 않은가? (`config.py`를 통해서만 환경변수로 로드)
- [ ] `.env`가 `.gitignore`에 포함되어 커밋되지 않는가?

검증 명령:
```bash
grep -rn "DISCORD_TOKEN\s*=\s*[\"']" --include="*.py"
grep -rn "redis://.*:.*@" --include="*.py"
git ls-files | grep -x ".env"   # 결과가 있으면 .env가 커밋된 것 — 즉시 조치
```

**한계:** 이미 커밋된 토큰은 grep으로 찾아도 git 히스토리에 남아있다. 토큰이 노출된 적이 있다면 Discord 개발자 포털에서 즉시 재발급한다.

## 2. 사용자 입력값 인젝션

- [ ] `/위치` 등 사용자 입력 문자열을 그대로 임베드/메시지에 출력할 때 `@everyone`, `@here`, 역할 멘션이 포함될 수 있음을 고려했는가?
  - 알림 메시지를 보낼 때는 `allowed_mentions=discord.AllowedMentions.none()`을 사용해 사용자가 입력한 위치 문자열로 인한 의도치 않은 멘션을 차단
- [ ] Redis 키/명령은 모두 클라이언트 라이브러리의 파라미터화된 호출(`client.set(key, value)`)로 구성되어 문자열을 직접 이어붙여 명령을 만들지 않는가? (SQL Injection과 동일한 패턴의 Redis 버전)

## 3. 길드/권한 검증

- [ ] 길드 한정 기능인데 DM(`interaction.guild_id is None`)에서 호출된 경우를 처리하는가?
- [ ] 관리자 전용 명령을 추가한다면 `@app_commands.checks.has_permissions(...)` 또는 `interaction.user.guild_permissions`로 검증하는가? (현재 `/위치`는 일반 사용자 명령이라 권한 검증 불필요)

## 4. 로깅

- [ ] `DISCORD_TOKEN`, Redis 연결 문자열을 로그에 남기지 않는가?
- [ ] 예외 로깅 시 `logging.exception(...)`으로 스택트레이스는 남기되, 토큰 값 자체를 포함한 객체를 통째로 출력하지 않는가?

## 5. 의존성/배포

- [ ] `requirements.txt`의 패키지 버전이 알려진 CVE가 있는 버전으로 고정되어 있지 않은가?
- [ ] `Dockerfile`이 root가 아닌 사용자로 실행되는가? (`USER appuser`, 현재 `Dockerfile` 참고)
- [ ] `docker-compose.yml`에서 Redis 포트가 불필요하게 외부에 노출되어 있지 않은가? (현재는 `bot` 서비스만 내부 네트워크로 접근, 호스트에 포트를 열지 않음 — 외부 노출이 필요해졌다면 반드시 재검토)
