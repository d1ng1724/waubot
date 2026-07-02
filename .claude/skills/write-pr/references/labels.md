# GitHub Labels Reference

이 저장소는 커스텀 라벨을 아직 정의하지 않았을 수 있다. PR 생성 전에 항상 `gh label list`로 실제 존재하는 라벨을 확인하고, 그중에서 선택한다. 존재하지 않는 라벨을 `gh pr create --label`에 넘기면 실패한다.

## 기본(default) GitHub 라벨 기준 매핑

별도 커스텀 라벨이 없다면 GitHub 저장소 생성 시 기본 제공되는 라벨을 사용한다:

| 라벨            | 사용 시점                                      |
|-----------------|-------------------------------------------------|
| `enhancement`   | 새 기능, 기존 기능 개선, 리팩토링               |
| `bug`           | 버그 수정                                       |
| `documentation` | 문서만 변경 (README, 주석 등)                   |

## 빠른 결정

```
버그 수정?            → bug
새 기능 또는 개선?     → enhancement
문서만 변경?           → documentation
애매하면?             → enhancement
```

## 커스텀 라벨이 생기면

저장소에 `release`, `ci/cd` 같은 커스텀 라벨이 추가되면 이 표를 갱신한다. 라벨 존재 여부는 절대 하드코딩해서 가정하지 말고 항상 `gh label list`로 확인한다.
