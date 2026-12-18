# 선생님 안내

선생님은 한 명이고, 학습자 명단에는 들어가지 않습니다.
아이들이 가입 코드를 입력하면 `roster.yml`이 저절로 늘어납니다.
GitHub 저장소 시크릿이나 변수는 필요 없습니다. 인원 상한도 없습니다.

## 자동 등록 켜기

코드는 선생님이 정합니다. 길고 추측하기 어려운 문장을 권합니다.
`--join-code 코드`처럼 인자로 주면 shell 기록에 남습니다. 프롬프트나 표준 입력을 쓰십시오.

```bash
# 새 저장소: 코드를 프롬프트로 두 번 입력합니다.
uv run sunreeview ops init-records-repo 새폴더 --records-repo OWNER/NAME --enroll open

# 이미 만든 저장소: 같은 프롬프트로 코드를 정합니다.
uv run sunreeview ops set-join-code 기록폴더
```

스크립트에서는 `--join-code-stdin`으로 표준 입력 한 줄을 읽을 수 있습니다.

- `--enroll closed`는 새 학습자를 받지 않습니다. 코드를 바꾸려면 `set-join-code`를 다시 씁니다.
- `set-join-code`는 `course.json`의 두 줄만 바꾸고 `tools/validate.pyz`를 새로 만듭니다.
- 바뀐 파일은 로컬 폴더에만 있습니다. 확인한 뒤 직접 commit하고 push합니다.
- `course.json`의 `join_public_key`는 공개 정보입니다. 코드가 아닙니다.

## 어떻게 등록되는가

1. 학습자가 앱의 동기화 화면에서 코드를 입력합니다. 앱은 코드로 자기 id에 서명합니다.
2. 서명이 첫 PR에 `learners/<id>/join.json`으로 실립니다.
3. 검증기가 공개 키로 서명을 확인하고 `roster.yml`에 학습자를 덧붙입니다.
4. 그 뒤 PR을 병합합니다. 이어지는 PR에는 서명이 필요 없습니다.

코드가 틀리거나 닫혀 있으면 PR에 `rejected` 라벨과 한국어 설명이 붙습니다.
설명에는 코드나 서명이 들어가지 않습니다.
운영자 화면 첫 줄의 "등록 현황"에서 등록 수와 최근 등록일을 봅니다.

## 한계

공개 키는 공개이므로 누구나 코드를 오프라인으로 대입해 볼 수 있습니다. scrypt는 시도마다 드는 비용만 높입니다. 그래서 긴 코드를 쓰십시오.

코드가 새어 나갔으면 `set-join-code`로 바꾸고 push합니다. 이미 등록된 학습자는 그대로입니다.
명단에서 빼려면 `roster.yml`의 `status`를 `paused`로 고칩니다.
