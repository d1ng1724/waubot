---
name: write-pr
description: base 브랜치 이후 커밋들로부터 PR 제목/본문/라벨을 생성하고 GitHub에 PR을 생성. base 브랜치 자동 감지, 라벨 선택, PR 생성까지 처리.
allowed-tools: Bash(git *:*), Bash(gh *:*), Bash(bash *create-pr.sh:*), Bash(cat *:*), Read, Write
---

## Step 1 — 컨텍스트 수집

base 브랜치는 하드코딩하지 않고 저장소의 기본 브랜치를 동적으로 조회한다 (이 저장소는 `main`이 기본 브랜치이며 `develop`은 없다):

```bash
git branch --show-current
BASE=$(gh repo view --json defaultBranchRef -q .defaultBranchRef.name)
git log "$BASE..HEAD" --oneline
git diff "$BASE...HEAD" --stat
git diff "$BASE...HEAD"
```

PR 템플릿이 있으면 읽는다 (없으면 건너뛰고 자유 형식으로 본문 작성):

```bash
cat .github/PULL_REQUEST_TEMPLATE.md 2>/dev/null || echo "(템플릿 없음 — 자유 형식으로 작성)"
```

## Step 2 — 라벨 결정

`${CLAUDE_SKILL_DIR}/references/labels.md`를 읽고 변경 내용에 맞는 라벨 1~2개를 선택한다. 커밋 type/scope 규칙은 `${CLAUDE_SKILL_DIR}/references/commit-conventions.md` 참고.

라벨이 실제로 저장소에 존재하는지 먼저 확인한다 (없는 라벨을 지정하면 `gh pr create`가 실패함):

```bash
gh label list --json name -q '.[].name'
```

## Step 3 — PR 내용 생성

**제목** — `[scope] description` 형식으로 3개 후보 생성:
- Scope: 변경된 파일 경로에서 추론 (`location`, `scheduler`, `redis`, `config`, `bot`, `docker` 등). 여러 영역에 걸치면 `[global]`, CI 변경이면 `[ci/cd]`
- Description: 한국어, 간결하게, 이모지 없이, 전체 50자 이내
- 클래스명/함수명/파일명 등 기술 용어는 backtick으로 감싼다 (예: `redis_client.py`, `clear_all_locations`)

**본문** — 템플릿이 있으면 그 구조를 따르고, 없으면 다음 구조 사용:
- `## 변경 사항`, `## 테스트 방법` 정도의 최소 섹션
- 한국어 합쇼체: `~하였습니다`, `~되었습니다`, `~추가하였습니다`
- 이모지 없이, 2500자 이내
- 고유명사/기술 식별자는 backtick으로 감싼다

## Step 4 — 본문 작성 및 미리보기

`PR_BODY.md`에 본문을 작성한 뒤 출력:

```
## PR 제목 후보
1. [title1]
2. [title2]
3. [title3]

## 선택된 라벨
- label1, label2

## PR 본문 미리보기
[body content]
```

AskUserQuestion으로 어떤 제목을 쓸지 확인한다 (옵션 1/2/3). 답변을 받기 전까지 진행하지 않는다.

## Step 5 — PR 생성

```bash
bash "${CLAUDE_SKILL_DIR}/scripts/create-pr.sh" "<확정된 제목>" "PR_BODY.md" "<label1>,<label2>"
```

생성 후 PR URL을 출력한다. 정리: `PR_BODY.md` 삭제.
