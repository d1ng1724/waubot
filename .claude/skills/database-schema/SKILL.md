---
name: database-schema
description: Redis 데이터 설계 가이드 — 키 네이밍 규칙, TTL/만료 전략, 자료구조 선택, SCAN 패턴 사용법.
---

# Redis 데이터 설계 가이드

waubot은 RDB 없이 Redis만 저장소로 사용한다. 스키마가 고정되어 있지 않으므로 키 네이밍 규칙과 자료구조 선택이 곧 "스키마"다.

## 키 네이밍 규칙

- 형식: `{도메인}:{guild_id}:{user_id}` (`redis_client.py`의 `location:{guild_id}:{user_id}` 참고)
- 도메인 prefix를 항상 앞에 붙여 `SCAN`으로 패턴 조회/일괄 삭제가 가능하도록 함
- 길드 ID를 키에 포함시켜 여러 서버에 봇이 추가되어도 데이터가 섞이지 않게 함 (봇이 여러 길드에 동시에 들어갈 수 있음을 항상 가정)

```python
def _key(guild_id: int, user_id: int) -> str:
    return f"location:{guild_id}:{user_id}"
```

## 자료구조 선택

| 데이터 형태                        | 자료구조       | 이유                                  |
|------------------------------------|----------------|---------------------------------------|
| 사용자 1명당 단일 값 (현재 위치)    | `STRING`       | 단순 get/set, 가장 가볍다              |
| 한 엔티티의 여러 필드               | `HASH`         | 필드 단위 부분 업데이트 가능 (`HSET`)  |
| 순서 없는 집합 (예: 등록된 user_id) | `SET`          | 중복 제거, 멤버십 확인이 빠름          |
| 시간순 이력                         | `LIST`/`ZSET`  | `ZSET`이면 timestamp를 score로 정렬   |

지금은 위치 하나만 저장하므로 `STRING`으로 충분하다. 필드가 늘어나면(예: 위치 + 메모) 그때 `HASH`로 전환을 고려한다 — 당장 필요 없는 구조로 미리 확장하지 않는다.

## TTL / 만료 전략

- 위치 데이터는 매일 자정에 `clear_all_locations()`로 일괄 삭제되므로 키 자체에 TTL을 걸 필요는 없다 (`cogs/scheduler.py`의 `reset_locations` 루프 참고)
- 새로운 키를 추가할 때, "자정 초기화 대상"인지 "영구 보관"인지를 먼저 정하고, 영구 보관이면 별도 prefix(`location:` 외)를 사용해 `clear_all_locations()`의 `location:*` 패턴에 걸리지 않도록 한다

## SCAN 사용 원칙

- `KEYS`는 사용하지 않는다 (전체 키 공간을 블로킹 스캔) — 항상 `SCAN`/`scan_iter` 사용
- 패턴 조회 후 일괄 삭제는 모은 키 목록을 `DELETE`에 한 번에 넘긴다 (`redis_client.clear_all_locations` 참고)

```python
async def get_all_locations(guild_id: int) -> dict[int, str]:
    locations: dict[int, str] = {}
    async for key in client.scan_iter(match=f"location:{guild_id}:*"):
        user_id = int(key.rsplit(":", 1)[1])
        locations[user_id] = await client.get(key)
    return locations
```
