# 선생님 안내

선생님이 한 번 준비하면 학습자는 저장소 이름과 Client ID만 입력해 동기화를 켭니다.
선생님은 앱의 설정 화면에서 운영자 화면을 엽니다. 명령줄 옵션도 환경 변수도 필요 없습니다.

## 1. 기록 저장소 만들기

기록 저장소는 공개 저장소입니다. 학습자의 기록이 여기에 모입니다.

```bash
uv run sunreeview ops init-records-repo 새폴더 --records-repo OWNER/NAME --title "과정 이름"
```

- 폴더는 비어 있거나 없어야 합니다.
- 검증기 workflow와 `tools/validate.pyz`가 함께 만들어집니다.
- 만든 폴더를 GitHub 공개 저장소로 올립니다. 이 단계는 직접 합니다.

## 2. OAuth App 등록하기

GitHub의 Settings, Developer settings, OAuth Apps에서 새 앱을 등록합니다.

1. `Enable Device Flow`를 켭니다.
2. `Expire user access tokens`를 끕니다. 켜 두면 학습자 토큰이 8시간 뒤에 만료됩니다.
3. 등록 뒤 Client ID를 복사합니다. 이 값은 공개해도 됩니다.

## 3. 학습자에게 알릴 값 두 개

- 기록 저장소 이름 `OWNER/NAME`
- OAuth App의 Client ID

학습자는 설정의 "코스 연결"에 두 값을 입력합니다. 자세한 순서는 [동기화](sync.md)에 있습니다.
앱을 나눠 주기 전에 `src/sunreeview/app/course_defaults.json`에 두 값을 넣어 빌드하면 학습자는 저장소 이름만 입력합니다.

## 4. 학습자 명단에 올리기

명단 밖의 학습자는 "승인 대기"로 쌓입니다. 기록 저장소의 `roster.yml`에 학습자를 적습니다.

```yaml
format_version: 1
learners:
  - github_id: 1234567
    enrolled: 2026-12-17
    status: active
```

- `github_id`는 로그인 이름이 아니라 숫자 id입니다.
- 학습자에게 로그인 이름을 받고 `https://api.github.com/users/로그인이름`을 열면 `id` 값이 보입니다.
- `roster.yml`은 선생님만 고칩니다.

## 5. 선생님 모드 켜기

1. 앱의 설정을 엽니다. "선생님 모드"에 기록 저장소 이름 `owner/name`을 입력합니다.
2. "켜기"를 누릅니다. 앱을 다시 열 필요는 없습니다.
3. "운영자 화면 열기"를 누릅니다.

- 설정은 데이터 폴더의 `ops.json`에 저장됩니다. 다음에 앱을 열면 자동으로 켜집니다.
- 앱은 공개 저장소를 읽기만 합니다. 30분마다 새로 받고 "지금 가져오기"로 바로 받을 수 있습니다.
- "끄기"를 누르면 운영자 화면이 다시 닫힙니다.

### 검증 즉시 실행 (선택)

운영자 화면의 "지금 검증 실행"은 GitHub 토큰이 있어야 합니다. 범위는 `repo`와 `workflow`입니다.

- 설정의 "GitHub 토큰" 칸에 붙여 넣고 "저장"을 누릅니다.
- 토큰은 데이터 폴더의 `ops-token` 파일(소유자만 읽기)에 저장됩니다.
- 화면, 로그, 응답에는 다시 나오지 않습니다.
- "토큰 지우기"나 "끄기"를 누르면 파일이 삭제됩니다.
- 환경 변수 `SUNREEVIEW_GITHUB_TOKEN`이 있으면 그 값이 먼저 쓰입니다.

토큰이 없어도 운영자 화면은 읽기 전용으로 모두 쓸 수 있습니다.

## 매달 할 일

60일에 한 번 기록 저장소에 활동을 만듭니다. 안 하면 GitHub의 예약 실행이 꺼집니다.
