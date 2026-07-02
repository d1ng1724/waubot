---
name: git-commit
description: 변경사항을 논리적 단위로 나눠 프로젝트 컨벤션에 맞는 Git 커밋을 생성.
allowed-tools: Bash
---

## 커밋 흐름

이 저장소는 Git Flow 없이 `main` 브랜치를 기준으로 작업한다. 별도 브랜치 생성 절차 없이 바로 커밋 흐름을 진행한다 (단, 진행 중인 큰 변경을 미완성 상태로 `main`에 올리면 안 되는 경우는 사용자에게 먼저 확인).

1. 변경사항 확인: `git status`, `git diff`
2. 논리적 단위로 분류 (기능 추가 / 버그 수정 / 리팩토링 등)
3. 단위별로 파일 그룹화
4. 그룹마다:
   - 관련 파일만 `git add`로 스테이징
   - 아래 규칙에 따라 커밋 메시지 작성
   - `git commit -m "message"`
5. `git log --oneline -n <count>`로 확인

## 커밋 메시지 규칙

형식: `type(scope): description`

- **Type**: `add` / `update` / `fix` / `refactor` / `ci/cd` / `docs` / `test` / `merge`
- **Scope**: 변경된 영역 — 전체 목록과 예시는 `${CLAUDE_SKILL_DIR}/references/scope-guide.md` 참고, type 컨벤션은 `${CLAUDE_SKILL_DIR}/references/commit-conventions.md` 참고
- **Description**: 한국어, 마침표 없이, `~한다/~된다`, `~하기`, `~합니다/~됩니다`, `~했습니다` 같은 종결형 지양
  - 좋은 예: `위치 저장 명령어 추가`, `자정 초기화 루프 시간대 버그 수정`, `redis 키 스캔 로직 개선`
- 제목 한 줄만 (본문 없음)
