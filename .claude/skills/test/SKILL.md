---
name: test
description: pytest로 테스트를 실행하고 결과를 분석. 변경된 파일을 기준으로 단일 테스트/전체 테스트 범위를 판단.
allowed-tools: Bash, Glob, Grep
---

## 테스트 범위 결정

사용자 요청 또는 변경된 파일을 기준으로 범위를 선택한다:

| 범위              | 명령어                                          |
|-------------------|--------------------------------------------------|
| 특정 테스트 함수  | `pytest tests/test_redis_client.py::test_set_location` |
| 특정 파일         | `pytest tests/test_redis_client.py`              |
| 전체              | `pytest`                                         |

discord.py의 cog/이벤트 핸들러는 대부분 `async def`이므로 `pytest-asyncio`가 필요하다. `requirements.txt`에 없다면 테스트 작성 전에 `pytest`, `pytest-asyncio`를 dev 의존성으로 추가한다.

## 테스트 실행

```bash
pytest -v
```

실패 원인을 자세히 봐야 하면 `-vv --tb=long`을 추가한다.

## 결과 분석

실행 후 다음을 보고한다:

- 전체 테스트 수 / 성공 / 실패 / 스킵
- 실행 시간
- 실패한 테스트마다:
  - 테스트 이름과 파일
  - 실패 메시지와 원인
  - 관련 스택트레이스 라인

실패가 있으면 관련 소스 파일(`redis_client.py`, `cogs/*.py`, `config.py`)을 읽고 가장 가능성 높은 원인을 제시한다.

## 테스트 작성 시 참고

- Redis 의존 코드는 실제 Redis 대신 `fakeredis`(asyncio 지원) 또는 테스트용 Redis 컨테이너를 사용해 격리한다
- discord.py의 `discord.Interaction`, `discord.Client` 등은 `unittest.mock`/`MagicMock`으로 스텁 처리하고, 명령어 핸들러가 호출하는 redis 헬퍼·응답 메서드가 올바른 인자로 호출되는지를 검증한다
