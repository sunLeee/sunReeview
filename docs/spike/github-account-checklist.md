# GitHub spike 계정 준비 체크리스트 (fork와 PR 방식)

계정은 2개입니다. 새로 만드는 것은 머신 계정 1개뿐입니다. 서버는 없습니다. 이 문서는 클릭 순서대로 따라 하는 안내입니다. 시험 항목은 `github-contract-p.md`에, 도구 사용법은 `github-automation.md`에 있습니다.

각 단계는 한 줄에 행동 하나입니다. 앞의 표시는 어느 계정의 어느 브라우저인지 뜻합니다. `[OPS 브라우저]`, `[LEARNER 브라우저]`, `[터미널]`입니다.

## 결정 (2026-12-17)

| 역할 | 계정 | 새로 만드는가 | 하는 일 |
|---|---|---|---|
| `OPS` (운영자) | 새 **머신 계정** | 예 | 공개 시험 저장소와 OAuth App을 소유합니다. PR을 병합합니다. |
| `LEARNER` (학습자) | 소유자의 기존 개인 계정 | 아니오 | 브라우저에서 코드 승인(device flow)만 누릅니다. 그 토큰으로 fork를 만들고 PR을 엽니다. |

근거는 GitHub 이용약관 B절입니다. 무료 계정은 한 사람당 1개입니다. 예외로 머신 계정 1개를 더 둘 수 있습니다. 머신 계정은 사람이 직접 만들고 자동화 작업에만 씁니다.
출처: [GitHub Terms of Service](https://github.com/github/docs/blob/main/content/site-policy/github-terms/github-terms-of-service.md)

## 하면 안 되는 것

1. 세 번째 계정을 만들지 않습니다.
2. 개인 계정으로 OAuth App이나 시험 저장소를 만들지 않습니다.
3. 머신 계정을 사람 계정처럼 일상 작업에 쓰지 않습니다.
4. 이메일 주소, 비밀번호, 복구 코드를 저장소 어디에도 쓰지 않습니다.
5. 토큰을 저장소 안에 두지 않습니다.
6. 실제 학습 데이터를 쓰지 않습니다. 합성 데이터만 씁니다.
7. 운영자 저장소를 공개한 동안 비밀이 될 만한 것을 올리지 않습니다.
8. 합성 데이터라도 LEARNER 개인 계정의 로그인 이름과 숫자 id는 공개 저장소(roster, 동의 profile, commit 작성자)에 그대로 남습니다. 이미 공개된 값이지만 알고 시작합니다. 시험 뒤 저장소를 지우거나 비공개로 바꿔도 이미 만들어진 fork와 clone에는 남습니다.

## 1단계. 브라우저 준비 (약 5분)

1. [LEARNER 브라우저] 프로필 2개를 만듭니다. 또는 일반 창 1개와 시크릿 창 1개를 씁니다.
2. 프로필 이름을 `OPS`와 `LEARNER`로 붙입니다. 두 계정이 섞이지 않게 하는 용도입니다.
3. [LEARNER 브라우저] 개인 계정에 로그인한 상태인지 확인합니다.

확인: 두 창에 서로 다른 계정이 보입니다.

## 2단계. 머신 계정 만들기 (약 10분)

1. [OPS 브라우저] `https://github.com/signup`을 엽니다.
2. [OPS 브라우저] 개인 계정과 다른 이메일 주소로 가입합니다. GitHub는 한 이메일을 한 계정에만 허용합니다.
3. 개인 계정에 이미 쓰는 주소이면 별칭 주소(`아이디+spike@gmail.com` 형태)를 시도합니다. **추측입니다:** 별칭이 통과할 것으로 봅니다.
4. [OPS 브라우저] 이름을 용도가 보이게 짓습니다. 예: `sunreeview-spike-ops`.
5. [OPS 브라우저] 이메일 인증 메일을 열어 인증합니다.
6. [OPS 브라우저] Settings, Profile의 Bio에 "Machine account for testing sunReeview. Operated by the repository owner."를 씁니다.
7. [OPS 브라우저] Settings, Password and authentication에서 2단계 인증을 켭니다.

확인: `OPS` 프로필에서 새 계정의 프로필 페이지가 열립니다.

## 3단계. 낡은 준비물 지우기

이전의 서버(릴레이) 방식은 GitHub App과 키를 썼습니다. 이 방식에서는 쓰지 않습니다. 있으면 지웁니다.

1. [OPS 브라우저] Settings, Developer settings, GitHub Apps에서 옛 시험용 App을 삭제합니다(App 설정 화면 아래쪽의 Advanced 안에 삭제 단추가 있다고 알고 있으나 화면 이름은 확인하지 못했습니다). 개인 계정으로 만들었다면 그쪽에서 지웁니다. 개인 키(`.pem`)는 App을 지워도 내 컴퓨터의 파일은 남으므로 아래 3번에서 따로 지웁니다.
2. [터미널] `ls -la ~/.sunreeview-spike`로 옛 파일을 봅니다.
3. [터미널] `rm -f ~/.sunreeview-spike/app-key.pem ~/.sunreeview-spike/app.curlrc`로 개인 키와 client secret 파일을 지웁니다.
4. [터미널] `rm -f ~/.sunreeview-spike/learner_tokens.json ~/.sunreeview-spike/old_tokens.json`로 옛 사용자 토큰을 지웁니다.
5. [LEARNER 브라우저] Settings, Applications, Authorized GitHub Apps에서 옛 App의 승인을 취소합니다.

## 4단계. OAuth App 등록 (약 5분)

1. [OPS 브라우저] Settings, Developer settings, OAuth Apps, New OAuth App을 엽니다.
2. [OPS 브라우저] Application name에 `sunreeview-spike`를 씁니다.
3. [OPS 브라우저] Homepage URL에 아무 URL(예: `https://example.com`)을 씁니다.
4. [OPS 브라우저] Authorization callback URL에 `https://example.com`을 씁니다. device flow는 이 주소를 쓰지 않습니다. 비워도 되는지는 확인하지 못했습니다.
5. [OPS 브라우저] `Enable Device Flow`를 체크합니다.
   - 등록 화면이나 등록 뒤 앱 설정 화면에 `Expire user access tokens`가 있으면 체크를 **해제**합니다. 결정 기록(`docs/design/decisions.md`)에 따라 토큰이 만료되지 않게 합니다.
6. [OPS 브라우저] Register application을 누릅니다.
7. [OPS 브라우저] 화면의 Client ID를 메모합니다. 비밀이 아닙니다.
8. [OPS 브라우저] Client secret은 만들지 않습니다. 필요 없습니다.

확인: 앱 설정 화면에서 `Enable Device Flow`가 체크되어 있고 `Expire user access tokens`는 체크되어 있지 않습니다(체크 상자 이름은 확인하지 못했습니다. 등록 화면에 없으면 등록 뒤 앱 설정 화면에서 찾습니다). 앱은 `OPS` 계정 소유입니다.

## 5단계. 시험 저장소 준비 (약 10분)

1. [OPS 브라우저] New repository를 엽니다.
2. [OPS 브라우저] 이름을 `sunreeview-spike`로 시작하게 짓습니다. 예: `sunreeview-spike`.
3. [OPS 브라우저] 공개(Public)로 만듭니다. 시험 동안 공개여야 fork가 됩니다.
4. [OPS 브라우저] `Add a README`를 체크하고 만듭니다. 기본 브랜치가 `main`이어야 합니다.
5. [터미널] 먼저 `mkdir -p -m 700 ~/.sunreeview-spike; chmod 700 ~/.sunreeview-spike`로 시험 폴더를 만듭니다. 이어서 저장소 루트에서 `uv run sunreeview ops init-records-repo ~/.sunreeview-spike/records-skel --records-repo OPS계정/sunreeview-spike`를 실행합니다.
6. [OPS 브라우저] 저장소 화면에서 Add file, Upload files를 엽니다.
7. [OPS 브라우저] `~/.sunreeview-spike/records-skel`의 파일을 끌어다 놓습니다. 폴더 `.github`와 `tools`도 올립니다. 점으로 시작하는 폴더(`.github`)를 웹 업로드가 받는지는 확인하지 못했습니다. 안 되면 건너뜁니다. K1이 workflow와 `validate.pyz`를 올립니다.
8. [OPS 브라우저] `main`에 바로 commit합니다.

확인: 저장소에 `.github/workflows/validate-records.yml`과 `tools/validate.pyz`가 보입니다. 올리지 않아도 K1이 올립니다. 그래도 `setup-check`를 위해 올려 둡니다.

## 6단계. 토큰 준비 (약 10분)

1. [터미널] `export SPIKE_DIR="$HOME/.sunreeview-spike"; mkdir -p -m 700 "$SPIKE_DIR"; chmod 700 "$SPIKE_DIR"`를 실행합니다.
2. [터미널] `GH_CONFIG_DIR="$SPIKE_DIR/gh-ops" gh auth login -h github.com -s repo,workflow --insecure-storage`를 실행합니다. `delete_repo`는 요청하지 않습니다. 도구는 저장소를 지우지 않습니다(지우기는 8단계에서 브라우저로 합니다). 이 설정 폴더는 시험 전용입니다. 평소 `gh` 로그인과 섞이지 않습니다. `--insecure-storage`는 토큰을 키링 대신 이 폴더의 파일에 둡니다. 평소 로그인의 키링 항목을 덮어쓰지 않으려는 것입니다. 정리 때 폴더째 지웁니다.
   - 사내 TLS 검사 환경에서는 인증서 오류가 납니다. macOS 신뢰 저장소를 `$SPIKE_DIR/ca-bundle.pem`으로 내보내고 `export SSL_CERT_FILE="$SPIKE_DIR/ca-bundle.pem"`을 지정합니다. 검증을 끄지 않습니다.
3. [OPS 브라우저] 안내하는 주소에서 코드를 승인합니다. 반드시 `OPS` 계정이어야 합니다.
4. [터미널] `( umask 077; GH_CONFIG_DIR="$SPIKE_DIR/gh-ops" gh auth token > "$SPIKE_DIR/ops-token" )`를 실행합니다. 토큰이 화면에 나오지 않습니다.
5. [터미널] `chmod 600 "$SPIKE_DIR/ops-token"; export SPIKE_OPS_TOKEN_FILE="$SPIKE_DIR/ops-token"`를 실행합니다.
6. [터미널] 환경 변수를 모읍니다. `export SPIKE_CONFIRM_TEMPORARY=yes SPIKE_REPO="OPS계정/sunreeview-spike" SPIKE_CLIENT_ID="<Client ID>"`.
7. [터미널] `uv run python -m scripts.spike_github setup-check`로 계획만 봅니다. 요청을 보내지 않습니다.
8. [터미널] `uv run python -m scripts.spike_github setup-check --run --ops-login OPS계정 --learner-login 개인계정`으로 빠진 것을 읽습니다.

확인: 빠진 것이 `LEARNER 토큰`뿐입니다. 그것은 S8이 만듭니다.

## 7단계. 시험 실행

1. [터미널] `uv run python -m scripts.spike_github all --run --ops-login OPS계정 --learner-login 개인계정`을 실행합니다.
2. [터미널] 출력된 주소와 코드를 확인합니다.
3. [LEARNER 브라우저] 그 주소를 열고 코드를 입력해 승인합니다. 승인 화면의 앱 이름과 범위(`public_repo`)를 읽고 누릅니다.
   - `Authorize` 단추는 조직 목록이 로딩된 뒤에 활성화됩니다. 최대 1~2분 걸립니다. 회색이어도 기다립니다.
4. [터미널] 도구가 끝날 때까지 기다립니다.
5. [터미널] `uv run python -m scripts.spike_github status`로 항목별 상태를 봅니다.
6. [터미널] `uv run python -m scripts.spike_github report`로 제안을 미리 봅니다. 문서 채우기와 판정은 `github-automation.md`를 따릅니다.

K3의 `schedule` 관찰은 10분 간격으로 몇 번 돈 뒤에 다시 `k3 --run`을 실행해야 의미가 있습니다. 7일 관찰은 따로 합니다.

## 8단계. 끝난 뒤 정리

오늘 실제로 한 순서입니다. 이 순서대로 합니다.

1. [LEARNER 브라우저] LEARNER의 fork `개인계정/sunreeview-spike`를 삭제합니다(Settings 맨 아래 Danger Zone의 Delete this repository). 운영자 저장소를 지우거나 비공개로 바꿔도 fork는 따로 남기 때문입니다.
2. [OPS 브라우저] 시험 저장소를 삭제합니다. 또는 Settings, General 맨 아래 Danger Zone의 Change repository visibility에서 비공개로 바꿉니다(단추 이름은 확인하지 못했습니다). 비공개로 바꾸는 쪽은 Actions가 계속 돌 수 있으니 삭제를 권합니다.
3. [OPS 브라우저] Settings, Developer settings, OAuth Apps에서 OAuth App 두 개를 모두 삭제합니다. 만료를 켠 첫 앱과 만료를 끈 둘째 앱입니다.
4. [LEARNER 브라우저] Settings, Applications, Authorized OAuth Apps에서 시험 앱의 승인을 취소합니다.
5. [터미널] `GH_CONFIG_DIR="$SPIKE_DIR/gh-ops" gh auth logout -h github.com`을 실행합니다.
6. [OPS 브라우저] Settings, Applications, Authorized OAuth Apps에서 GitHub CLI의 승인을 취소해도 됩니다.
7. [터미널] 필요한 값을 문서로 옮긴 뒤 `rm -rf "$SPIKE_DIR"`(`~/.sunreeview-spike`)로 지우고 클립보드를 비웁니다. `ca-bundle.pem`도 함께 지워집니다.
8. 머신 계정은 지우지 않아도 됩니다. Phase 4의 e2e에서 다시 씁니다.

## 모르는 것

- 머신 계정을 만들 때 별칭 이메일이 통과하는지는 확인하지 못했습니다.
- `gh auth token`이 내보낸 OAuth 토큰으로 workflow 파일을 올릴 수 있는지는 시험에서 확인합니다. 안 되면 K1이 올리기 단계에서 멈춥니다.
- OAuth App에 `Authorization callback URL`을 비울 수 있는지는 확인하지 못했습니다. 안 되면 아무 URL을 씁니다.
- 웹 화면의 이름(Developer settings, OAuth Apps, Enable Device Flow, Authorized OAuth Apps, Danger Zone의 단추)은 기억에 기댄 것이고 이 문서를 쓰면서 화면을 열어 보지 못했습니다. 다르면 그 화면의 이름을 따릅니다.
- 학습자 쪽 `public_repo`가 fork와 PR에 충분한지는 S8이 확인합니다.
