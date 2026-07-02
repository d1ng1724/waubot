# Commit & PR Conventions

## Commit Message Format

`type(scope): description`

- **Types**: `add` / `update` / `fix` / `refactor` / `ci/cd` / `docs` / `test` / `merge` (영문)
- **Scope**: 변경 영역 이름 — `location`, `scheduler`, `redis`, `config`, `bot`, `docker` 등 (전체 가이드는 `git-commit` 스킬의 `references/scope-guide.md` 참고)
- **Description**: 한국어, 마침표 없이, 종결형(`~한다/~된다`, `~하기`, `~합니다/~됩니다`, `~했습니다`) 지양
  - 좋은 예: `위치 저장 명령어 추가`, `자정 초기화 루프 시간대 버그 수정`, `redis 연결 로직 개선`
- 제목 한 줄만 (본문 없음)

## Scope 규칙

waubot은 단일 봇 프로젝트이므로 scope는 **기능/모듈 영역**을 의미한다:

```
// 올바른 예
add(location): 위치 조회 명령어 추가
fix(scheduler): 자정 초기화 시간대 오류 수정
update(redis): 키 스캔 패턴 수정

// 지양 — 너무 광범위하거나 의미 없는 scope
fix(bot): 버그 수정
update(misc): 코드 수정
```

여러 영역에 걸친 전역 변경에만 module-level scope를 사용한다:

```
refactor(global): 에러 처리 구조 개선
update(ci/cd): GitHub Actions 워크플로우 추가
```
