# {{title}}: 학습 기록 저장소

이 저장소는 sunReeview 학습 기록을 모읍니다. 서버는 없습니다. GitHub Actions 검증기가 일합니다.

## 기록은 공개입니다

**이 저장소는 공개입니다. 학습자의 기록을 인터넷의 누구나 읽을 수 있습니다.**
다른 학습자의 폴더도 읽을 수 있습니다. 한 번 올라간 기록은 fork 와 clone 에 남습니다.
삭제를 요청해도 이미 만들어진 사본은 지워지지 않습니다.
학습자는 앱의 동의 화면에서 이 사실을 확인한 뒤에만 동기화합니다.
앱의 로그인은 `public_repo` 범위를 씁니다. 학습자의 모든 공개 저장소에 쓰기 권한을 줍니다.

## 구성

| 경로 | 내용 |
|---|---|
| `course.json` | 코스 설정. 운영자만 고칩니다. |
| `roster.yml` | 등록 명단. 운영자만 고칩니다. |
| `learners/<숫자 id>/` | 학습자 한 명의 기록. 학습자 PR 로만 바뀝니다. |
| `tools/validate.pyz` | 검증기. 외부 패키지 없이 `python3` 만으로 돕니다. |
| `.github/workflows/validate-records.yml` | 10분마다 검증기를 돌립니다. |

## 운영 방법

1. 이 폴더를 GitHub 의 공개 저장소 `{{records_repo}}` 로 올립니다.
2. 저장소 Settings, Actions, General 에서 Workflow permissions 를 "Read and write" 로 둡니다.
3. Settings, Actions 에서 Actions 를 켭니다. 공개 저장소의 표준 러너는 무료입니다.
4. `main` 의 force-push 와 삭제를 막는 ruleset 을 둡니다.
5. 학습자를 `roster.yml` 에 추가합니다. 숫자 id 는 `https://api.github.com/users/<로그인>` 에서 봅니다.
6. 검증 결과를 봅니다. Actions 탭의 `validate-records` 와 PR 의 라벨을 봅니다.

검증기는 PR 마다 다음을 합니다.

- 작성자 id 와 fork 소유자 id 가 같은지 봅니다.
- 변경이 `learners/<작성자 id>/` 의 `profile.json` 과 `events/**` 뿐인지 봅니다.
- 기존 파일이 main 의 파일에 이어 붙인 것인지 바이트로 비교합니다.
- 통과하면 head sha 를 고정해 merge commit 으로 병합합니다.
- 명단에 없으면 라벨 `pending-approval` 을 붙입니다. 명단에 추가하면 다음 주기에 병합합니다.
- 위반하면 라벨 `rejected` 와 코드 목록 코멘트를 남깁니다. 같은 코멘트를 반복하지 않습니다.

## 학습자 초대 방법

1. 학습자에게 sunReeview 앱과 이 저장소 주소 `{{records_repo}}` 를 알려 줍니다.
2. 학습자가 앱에서 GitHub 로그인 후 동의 화면을 읽고 동기화를 켭니다.
3. 앱이 fork 를 만들고 PR 을 엽니다. 처음에는 `pending-approval` 이 붙습니다.
4. 학습자의 숫자 id 를 `roster.yml` 에 `status: active` 로 추가합니다.
5. 다음 검증 주기에 PR 이 병합됩니다. 이어지는 동기화는 자동으로 병합됩니다.

## 가입 코드로 자동 등록

`course.json` 의 `enrollment_mode` 가 `open` 이면 학습자가 가입 코드로 스스로 등록합니다.

- 코드는 선생님이 정합니다. 저장소에는 코드가 아니라 공개 키(`join_public_key`)만 있습니다.
- 학습자 앱이 자기 id 에 서명해 `learners/<id>/join.json` 으로 보냅니다. 검증기가 확인합니다.
- 맞으면 검증기가 `roster.yml` 에 학습자를 덧붙이고 PR 을 병합합니다. 인원 상한은 없습니다.
- 코드는 `sunreeview ops set-join-code <폴더>` 로 바꿉니다. 코드는 프롬프트로 입력합니다.
- 코드를 명령 인자로 주면 shell 기록에 남습니다. `--join-code-stdin` 이나 프롬프트를 쓰십시오.
- 한계: 공개 키로 코드를 오프라인에서 대입해 볼 수 있습니다. 긴 코드를 쓰십시오.

## 자동 중단 대비 (keepalive)

공개 저장소의 예약 workflow 는 60일 동안 저장소 활동이 없으면 GitHub 가 끕니다.
학습자 PR 의 병합은 활동입니다. 조용한 기간에는 한 달에 한 번 다음 중 하나를 합니다.

- `roster.yml` 의 주석 같은 작은 변경을 commit 합니다.
- Actions 탭에서 `validate-records` 를 "Run workflow" 로 한 번 실행합니다.

꺼졌다면 Actions 탭에서 workflow 를 다시 켭니다.

## 보안 규칙

- workflow 는 `schedule` 과 `workflow_dispatch` 만 씁니다. `pull_request_target` 은 쓰지 않습니다.
- 검증기는 PR 의 파일을 API 로 읽어 데이터로만 검사합니다. PR 의 코드를 실행하지 않습니다.
- `.github/**` 와 `tools/**` 를 바꾸는 PR 은 거부됩니다. 이 파일들은 `main` 의 것만 믿습니다.
- `tools/validate.pyz` 는 sunReeview 의 `scripts/build_validator_pyz.py` 로 다시 만듭니다.
