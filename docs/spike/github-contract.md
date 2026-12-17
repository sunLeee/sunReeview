<!-- spike-report: github-contract -->
# GitHub 계약 spike 보고서 (프로필 R)

이 문서는 Phase 1 Lane E의 산출물이자 시험 기록지입니다. 전송 프로필 R(비공개 운영자 리포와 GitHub App 릴레이)이 기대하는 GitHub 동작을 계정 2개(소유자의 개인 계정 1개와 머신 계정 1개)로 실제로 한 번 돌려 보고, 그 결과를 항목마다 적습니다.

- 이 문서는 틀입니다. 모든 항목이 처음에는 "미확인"입니다. 실제 시험은 소유자가 직접 합니다.
- 틀을 만든 쪽은 GitHub API를 호출하지 않았습니다. 아래 명령은 문서와 계약에서 가져온 예시이고 한 번도 실행하지 않았습니다. 응답 형식이나 옵션 이름이 다르면 실제 응답을 기준으로 고치고 증거 칸에 적습니다.
- 대상은 7.6절 Lane E의 프로필 R 항목 8개입니다: S1, S2, S7, S9, S10, S11, K6, K12.
- 프로필 P(대안, 구현하지 않음)의 항목 S8, S12, K1, K2, K3은 하지 않습니다. K5는 R에서 Phase 4에 확인합니다. 나머지 미검증 항목의 배치는 계획 v2 7.13절에 있습니다.
- 근거 문서: `docs/design/anki-port-plan-v2.md` 7.6절(exit check 14), 7.13절, 3.16절, 1.15절, `docs/design/data-contract.md` 11.4절, 18.2절.

## 결과 칸을 적는 법

항목마다 `- 결과:` 줄이 하나 있습니다. 값은 아래 셋 중 하나입니다. 글자를 그대로 씁니다.

| 값 | 뜻 |
|---|---|
| `확인` | 계약이 기대한 대로 동작했습니다. 증거 칸에 근거를 적습니다. |
| `불일치(대안 기록)` | 기대와 달랐습니다. 무엇이 달랐는지는 증거 칸에, 계약을 어떻게 바꿀지는 대안 칸에 적습니다. |
| `미확인` | 아직 시험하지 않았거나 끝내지 못했습니다. 처음 상태입니다. |

예시입니다. 이 예시는 검사 대상이 아닙니다.

```text
- 결과: 확인
- 대안: (불일치일 때만 적습니다)
- 증거: 2026-12-20 `OPS`(머신 계정)로 실행. HTTP 200, id 필드 존재. 출력 요약은 아래.
```

규칙은 다음과 같습니다.

1. `- 결과:` 줄은 항목마다 정확히 하나여야 합니다. 항목 제목(`### S1. ...`)은 지우거나 바꾸지 않습니다.
2. exit check 14는 8개 항목이 모두 `확인` 또는 `불일치(대안 기록)`이고 `미확인`이 0개일 때 통과합니다.
3. `불일치(대안 기록)`를 쓰면 대안 칸이 비어 있지 않아야 합니다. `확인`과 `불일치`는 증거 칸이 비어 있지 않아야 합니다. 기본 검사는 이 두 가지를 경고만 하고, `--strict`를 주면 실패로 봅니다.
4. 검사 스크립트는 비밀값처럼 보이는 문자열(`gh?_` 접두사의 토큰, 개인 키 블록, JWT)이 문서에 있으면 실패로 처리합니다. 값은 출력하지 않고 줄 번호만 알려 줍니다.

완성한 뒤에 다음 명령으로 검사합니다. 종료코드 0이 통과, 1이 실패입니다.

```bash
uv run python scripts/check_spike_report.py docs/spike/github-contract.md
```

## 1. 준비 절차

시험 전체에 드는 계정과 도구입니다. 순서대로 따라 합니다.

### 1.1 필요한 것

| 필요한 것 | 내용 |
|---|---|
| GitHub 계정 2개 | 운영자 역할 `OPS`는 이 시험을 위해 새로 만드는 **머신 계정**입니다. 학습자 역할 `LEARNER`는 소유자의 기존 개인 계정입니다. 계정을 3개 이상 만들지 않습니다. 만드는 절차는 `github-account-checklist.md`에 있습니다. |
| 임시 비공개 리포 1개 | `OPS` 소유. 기록 저장소와 비공개 덱 저장소를 겸합니다. 이름 예: `sunreeview-spike`. |
| GitHub App 1개 | `OPS` 소유로 등록합니다. 1.3절에 등록 절차가 있습니다. |
| 브라우저 프로필 2개 | `OPS`와 `LEARNER`가 동시에 로그인할 수 있게 일반 창과 시크릿 창, 또는 프로필 2개를 씁니다. |
| 명령 도구 | `gh`, `curl`(7.84 이상), `jq`, `openssl`, `git`, `uv`. macOS 기준입니다. |

계정 수의 근거입니다. GitHub 이용약관 B절(Account Terms)은 한 사람이 가질 수 있는 무료 계정을 1개로 제한합니다. 예외로 사람이 직접 만들고 자동화 작업에만 쓰는 머신 계정을 무료 개인 계정에 더해 1개까지 허용합니다. 그래서 `OPS`는 머신 계정으로, `LEARNER`는 기존 개인 계정으로 정했습니다(2026-12-17 결정). 약관 전체가 아니라 계정 조항만 읽었고 법률 자문은 아닙니다. 계정 이름과 이메일은 이 문서에 쓰지 않습니다.

### 1.2 작업 디렉터리와 비밀값 규칙

모든 임시 파일은 저장소 밖의 새 디렉터리 하나에 둡니다. 시험이 끝나면 통째로 지웁니다.

`/tmp`는 재부팅하면 지워질 수 있으므로 홈 디렉터리 아래에 둡니다. 개인 키를 잃으면 다시 발급해야 합니다.

```bash
export SPIKE_DIR="$HOME/.sunreeview-spike"
mkdir -m 700 "$SPIKE_DIR"      # 이미 있으면 그대로 씁니다
umask 077                      # 이 셸에서 만드는 파일은 모두 소유자만 읽습니다
```

**비밀값 규칙. 시험 중 항상 지킵니다.**

1. 토큰, 개인 키(`.pem`), client secret, refresh 토큰, 설치 토큰을 이 저장소의 어떤 파일에도 쓰지 않습니다. 이 문서, 스크립트, 로그, 셸 기록, 이슈, 채팅 모두 포함입니다.
2. 비밀값은 `$SPIKE_DIR` 안의 0600 파일이나 환경 변수에만 둡니다. 저장소 안에 두지 않습니다.
3. 토큰을 명령행 인수에 직접 쓰지 않습니다. `ps`에 보입니다. 헤더는 `-H @파일`, 본문 값은 `--data-urlencode "이름@파일"`, 인증 정보는 `curl -K 파일`로 넘깁니다. 아래 예시가 이 방식입니다.
4. `curl -v`와 `--trace` 출력은 증거로 붙이지 않습니다. Authorization 헤더가 그대로 찍힙니다. 응답 JSON은 `jq`로 필요한 필드만 뽑아 붙입니다.
5. 증거 칸에는 비밀값 대신 자리표시자를 씁니다. 토큰은 접두사 4글자와 길이만 적습니다(예: `ghu_ (길이 40)`). 토큰의 형식과 길이는 고정이라고 가정하지 않습니다.
6. 두 계정의 login, 숫자 id, installation id, 리포 이름은 공개 정보이므로 써도 됩니다. 이메일 주소, 비밀번호, 복구 코드는 쓰지 않습니다.
7. 보고서를 커밋하기 전에 다음 검사를 합니다. 아무것도 나오지 않아야 합니다.

```bash
grep -nE 'gh[pousr]_[A-Za-z0-9]{20,}|github_pat_|PRIVATE KEY|eyJ[A-Za-z0-9_-]{10,}\.' docs/spike/*.md
```

8. 시험 중 비밀값이 새어 나갔다고 의심되면 해당 토큰을 즉시 폐기합니다. App 삭제가 가장 빠릅니다. `LEARNER` 계정에서는 앱 승인도 취소합니다(1.5절).
9. `gh`는 평소 로그인과 섞이지 않도록 설정 디렉터리를 따로 씁니다(1.4절). 평소 로그인 상태를 바꾸지 않습니다.

### 1.3 GitHub App 등록 (`OPS` 계정)

`OPS`로 로그인한 브라우저에서 Settings, Developer settings, GitHub Apps, New GitHub App으로 갑니다. 아래 외의 값은 기본값으로 둡니다.

| 칸 | 값 | 이유 |
|---|---|---|
| GitHub App name | `sunreeview-spike-<임의 숫자>` | 이름은 전역에서 유일해야 합니다. |
| Homepage URL | 임의의 URL(예: 저장소 주소) | 필수 칸입니다. 시험에는 쓰지 않습니다. |
| Callback URL | 비워 둡니다 | device flow는 callback이 필요 없습니다. |
| Expire user authorization tokens | 켭니다 | 2027-01-05 이후 새 앱은 만료 토큰만 받습니다. S9의 refresh 시험에 필요합니다. |
| Request user authorization (OAuth) during installation | 끕니다 | 설치와 로그인을 분리합니다. |
| Enable Device Flow | 켭니다 | 학습자 앱의 로그인 방식입니다(1.15절). |
| Webhook, Active | 끕니다 | 릴레이는 webhook을 쓰지 않습니다. |
| Repository permissions, Contents | Read and write | 기록 저장소에 commit과 병합을 합니다. 덱 저장소는 실제로는 읽기만 줍니다(3.16절). 이 시험은 리포 1개로 둘 다 확인하므로 쓰기를 줍니다. |
| Repository permissions, Metadata | Read-only | 필수입니다. |
| Account permissions | 모두 No access | 사용자 토큰은 신원 증명용이고 권한이 없어야 합니다. S7이 이것을 확인합니다. |
| Where can this GitHub App be installed | Any account | `LEARNER`가 로그인할 수 있어야 합니다. `Only on this account`에서도 `LEARNER`의 device flow가 되는지는 확인하지 못했습니다. 이 설정에서 막히면 증거 칸에 적습니다. |

등록 뒤에 다음을 합니다.

1. 앱 설정 페이지에서 **App ID**와 **Client ID**를 적어 둡니다. 둘 다 비밀이 아닙니다.
2. Generate a private key로 `.pem`을 받습니다. 받은 즉시 옮기고 권한을 줄입니다.

```bash
mv ~/Downloads/<앱 이름>.<날짜>.private-key.pem "$SPIKE_DIR/app-key.pem"
chmod 600 "$SPIKE_DIR/app-key.pem"
```

3. Generate a new client secret으로 secret을 만들어 클립보드에 복사합니다. S10에만 씁니다. 화면에 찍지 않고 파일로 옮기고 클립보드를 비웁니다.

```bash
printf 'user = "%s:%s"\n' "$CLIENT_ID" "$(pbpaste)" > "$SPIKE_DIR/app.curlrc"
pbcopy < /dev/null
```

4. 앱 페이지의 Install App에서 `OPS` 계정에 설치합니다. Only select repositories로 임시 리포 하나만 고릅니다. 설치 뒤 주소 끝의 숫자가 **installation id**입니다(`.../settings/installations/<id>`).
5. `LEARNER`는 앱을 설치하지 않습니다. 학습자 앱은 device flow로 로그인만 하고 저장소 권한을 받지 않습니다(3.16절).

### 1.4 환경 변수, 임시 리포, 공통 함수

값은 자리표시자입니다. 직접 바꿔 넣습니다.

```bash
export OPS_LOGIN="<OPS 계정 login>"
export LEARNER_LOGIN="<LEARNER 계정 login>"
export REPO="$OPS_LOGIN/sunreeview-spike"
export APP_ID="<App ID>"
export CLIENT_ID="<Client ID>"
export INSTALLATION_ID="<installation id>"
export ACCEPT="Accept: application/vnd.github+json"
export APIVER="X-GitHub-Api-Version: 2022-11-28"

# gh는 이 시험 전용 설정 디렉터리를 씁니다. 토큰은 키체인이 아니라 이 디렉터리에 저장됩니다.
export GH_CONFIG_DIR="$SPIKE_DIR/gh-ops"
gh auth login --hostname github.com --git-protocol https --insecure-storage   # OPS 계정으로

gh repo create "$REPO" --private --description "sunReeview spike (temporary)"
```

시험 데이터를 심습니다. 합성 데이터만 씁니다. 실제 덱이나 학습 기록을 넣지 않습니다.

```bash
cd "$SPIKE_DIR" && gh repo clone "$REPO" work && cd work
git switch -c main 2>/dev/null || true
mkdir -p decks/spike learners
printf 'learners: {}\n' > roster.yml
printf '{"format_version":1}\n' > course.json
printf '{"note":"spike"}\n' > decks/spike/note-0001.json
git add -A && git commit -m "seed" && git push -u origin main
```

여러 항목에서 쓰는 함수입니다. 셸에 붙여 넣습니다.

```bash
# 토큰을 담은 헤더 파일을 만듭니다. 인수에 토큰이 드러나지 않습니다.
authhdr() { printf 'Authorization: Bearer %s\n' "$2" > "$SPIKE_DIR/$1.hdr"; }

# GitHub App JWT를 만듭니다(10분 유효).
app_jwt() {
  b64() { openssl base64 -A | tr '+/' '-_' | tr -d '='; }
  local now h p s
  now=$(date +%s)
  h=$(printf '{"alg":"RS256","typ":"JWT"}' | b64)
  p=$(printf '{"iat":%d,"exp":%d,"iss":"%s"}' $((now-60)) $((now+540)) "$CLIENT_ID" | b64)
  s=$(printf '%s.%s' "$h" "$p" | openssl dgst -sha256 -sign "$SPIKE_DIR/app-key.pem" | b64)
  printf '%s.%s.%s' "$h" "$p" "$s"
}

# 설치 토큰을 발급해 $SPIKE_DIR/inst.json과 inst.hdr에 저장합니다.
# 인수가 있으면 요청 본문으로 씁니다(예: '{"permissions":{"contents":"read"}}').
mint_installation_token() {
  local body="${1-}"; [ -n "$body" ] || body='{}'
  authhdr jwt "$(app_jwt)"
  printf '%s' "$body" > "$SPIKE_DIR/mint.body"
  curl -sS -X POST -H @"$SPIKE_DIR/jwt.hdr" -H "$ACCEPT" -H "$APIVER" \
    --data @"$SPIKE_DIR/mint.body" \
    "https://api.github.com/app/installations/$INSTALLATION_ID/access_tokens" \
    > "$SPIKE_DIR/inst.json"
  authhdr inst "$(jq -r .token "$SPIKE_DIR/inst.json")"
  jq '{expires_at, permissions, repository_selection}' "$SPIKE_DIR/inst.json"
}

# git에 설치 토큰을 줍니다. URL이나 .git/config에 쓰지 않고, 이 호출에서만 환경으로 넘깁니다.
# 사용: with_inst_token git -C "$SPIKE_DIR/work" push origin main
with_inst_token() (
  export GIT_CONFIG_COUNT=2
  export GIT_CONFIG_KEY_0=http.extraHeader
  GIT_CONFIG_VALUE_0="Authorization: Basic $(printf 'x-access-token:%s' \
    "$(jq -r .token "$SPIKE_DIR/inst.json")" | base64 | tr -d '\n')"
  export GIT_CONFIG_VALUE_0
  export GIT_CONFIG_KEY_1=credential.helper GIT_CONFIG_VALUE_1=
  "$@"
)
```

### 1.5 정리 (시험이 끝난 뒤)

1. App 설정에서 installation을 지우고 App을 삭제합니다. 개인 키와 client secret이 함께 무효가 됩니다.
2. 임시 리포를 지웁니다(`gh auth refresh -s delete_repo` 뒤 `gh repo delete "$REPO" --yes`). 머신 계정은 Phase 4의 e2e에서 다시 쓸 수 있으므로 지우지 않아도 됩니다. 지우면 그때 다시 만듭니다. `LEARNER` 개인 계정은 지우지 않습니다.
3. `rm -rf "$SPIKE_DIR"`로 임시 디렉터리를 지우고 `pbcopy < /dev/null`로 클립보드를 비웁니다.
4. `LEARNER` 계정의 Settings, Applications, Authorized GitHub Apps에서 이 App의 승인을 취소합니다. 브라우저에서 두 계정의 로그인 세션을 로그아웃합니다.
5. 증거로 붙인 값에 비밀이 없는지 1.2절의 `grep`으로 다시 확인합니다.

### 1.6 시험 순서 제안

S7(사용자 토큰)을 먼저 하면 S9와 S10이 같은 토큰을 씁니다. S2는 K12 전에 합니다. S11과 K6은 한도를 건드리므로 마지막에 합니다. 이 순서는 제안이고 필수가 아닙니다.

1. S7, S10, S9
2. S2, K12
3. S1
4. S11
5. K6

## 2. 항목별 시험

### S1. dulwich로 토큰 인증 단일 브랜치 HTTPS push

| 칸 | 내용 |
|---|---|
| 확인할 것 | dulwich(`~=1.2`)가 토큰을 password로 넘겨 실제 GitHub의 비공개 리포에 단일 브랜치를 HTTPS로 push하는지. 다른 ref가 바뀌지 않고, 토큰이 URL이나 `.git/config`에 남지 않는지. |
| 계약 위치 | 계획 v2 7.13절 S1(공통, 교사 게시), 1.15절 토큰 취급 규칙 3. 계약 12.3절. |
| 기대 결과 | 설치 토큰(`ghs_`)과 username `x-access-token`으로 push가 성공합니다. 잘못된 토큰은 30초 안에 인증 오류로 끝납니다. 토큰은 디스크에 남지 않습니다. |

**방법**

1. 설치 토큰을 발급해 환경 변수로 넘깁니다(변수는 이 셸에만 있고 파일에 쓰지 않습니다).

```bash
mint_installation_token
export SPIKE_TOKEN="$(jq -r .token "$SPIKE_DIR/inst.json")"
```

2. 아래 스크립트를 `$SPIKE_DIR/s1_push.py`로 저장해 실행합니다. 저장소 프로젝트와 섞이지 않도록 `--no-project`를 씁니다. dulwich 1.2의 API 이름이 다르면 고쳐 쓰고 증거 칸에 적습니다.

```python
import os
import tempfile

from dulwich import porcelain
from dulwich.repo import Repo

url = f"https://github.com/{os.environ['REPO']}.git"  # URL에 토큰을 넣지 않습니다
work = tempfile.mkdtemp(prefix="s1-", dir=os.environ["SPIKE_DIR"])
repo = Repo.init(work)
with open(os.path.join(work, "s1.txt"), "w") as handle:
    handle.write("spike s1\n")
porcelain.add(repo, paths=[os.path.join(work, "s1.txt")])
who = b"spike <spike@example.invalid>"
porcelain.commit(repo, message=b"spike s1", author=who, committer=who)
branch = porcelain.active_branch(repo)
porcelain.push(
    repo,
    url,
    refspecs=[b"refs/heads/" + branch + b":refs/heads/spike-s1"],
    username="x-access-token",
    password=os.environ["SPIKE_TOKEN"],
)
print("pushed", work)
```

```bash
uv run --no-project --with 'dulwich~=1.2' python -I "$SPIKE_DIR/s1_push.py"
```

3. 결과를 확인합니다.

```bash
gh api "repos/$REPO/branches" --jq '.[].name'            # spike-s1이 생기고 main은 그대로여야 합니다
gh api "repos/$REPO/commits/main" --jq .sha              # push 전의 main sha와 같아야 합니다
grep -rlFf <(printf '%s' "$SPIKE_TOKEN") "$SPIKE_DIR"/s1-* \
  && echo "토큰이 디스크에 있습니다" || echo "토큰 없음"
```

4. 변형을 시험합니다.

| 변형 | 토큰 | 기대 | 판정에 쓰는가 |
|---|---|---|---|
| A | 설치 토큰(`ghs_`), username `x-access-token` | push 성공 | 예 |
| B | `OPS` 계정이 device flow(S7 절차)로 받은 사용자 토큰(`ghu_`) | 계약은 R에서 이 경로를 쓰지 않습니다(1.15절 규칙 8). 되는지만 기록합니다. | 아니오, 기록만 |
| C | 틀린 토큰(`SPIKE_TOKEN=bad`) | 인증 오류로 30초 안에 끝남. 멈추지 않음 | 예 |

**관찰해 기록할 값**: 변형별 성공 여부와 오류 메시지, push 소요 시간, dulwich 버전, 토큰이 디스크에 있는지.

**불일치일 때 대안 후보(미검증)**: 시스템 `git`과 임시 askpass로 push합니다(1.15절 규칙 6). 교사 게시는 REST Git Data API로 바꿉니다(계약 12.3절).

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S2. 설치 토큰으로 비공개 리포 archive 다운로드

| 칸 | 내용 |
|---|---|
| 확인할 것 | GitHub App의 설치 토큰(Contents 읽기)으로 비공개 리포의 tarball을 받을 수 있는지. `ref`에 40자리 commit sha를 줘도 되는지. |
| 계약 위치 | 계획 v2 7.13절 S2, 계약 3.2절(비공개 덱 전달), 11.4절의 `GET /v1/deck/<repo>/archive?ref=<sha>`. |
| 기대 결과 | 302 뒤 200으로 tar.gz를 받고 `tar -tzf`가 열립니다. archive에 `.git`이 없습니다. 권한이 없는 토큰이나 다른 리포는 404 또는 403입니다. |

**방법**

1. Contents 읽기만 가진 설치 토큰을 발급합니다.

```bash
mint_installation_token '{"permissions":{"contents":"read"}}'
SHA="$(curl -sS -H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" -H "$APIVER" \
  "https://api.github.com/repos/$REPO/commits/main" | jq -r .sha)"
```

2. branch 이름과 sha 두 가지로 archive를 받습니다. 리디렉션 대상은 다른 호스트이므로 curl이 Authorization 헤더를 자동으로 빼는지도 확인합니다(`--location-trusted`를 쓰지 않습니다).

```bash
for ref in main "$SHA"; do
  curl -sS -L -o "$SPIKE_DIR/s2-$ref.tar.gz" -D "$SPIKE_DIR/s2-$ref.head" \
    -w 'status=%{http_code} size=%{size_download} time=%{time_total}s redirects=%{num_redirects}\n' \
    -H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" -H "$APIVER" \
    "https://api.github.com/repos/$REPO/tarball/$ref"
  tar -tzf "$SPIKE_DIR/s2-$ref.tar.gz" | head -5
done
```

3. archive 최상위 디렉터리 이름의 sha 접두사가 `$SHA`와 맞는지 보고, `.git`이 없는지 확인합니다.
4. 음성 대조군입니다. 같은 요청을 (가) 토큰 없이, (나) 다른 리포 이름으로, (다) 권한을 뺀 설치 토큰(`{"permissions":{"issues":"read"}}`)으로 보내 상태 코드를 기록합니다.

**관찰해 기록할 값**: 상태 코드와 리디렉션 횟수, archive 크기와 시간, 최상위 디렉터리 이름 형식, `.git` 유무, 음성 대조군의 상태 코드.

**불일치일 때 대안 후보(미검증)**: 릴레이가 설치 토큰으로 `git clone --depth 1`을 하고 직접 tar.gz로 만들어 전달합니다. 비공개 덱은 첫 릴리스에서 지원하지 않기로 합니다(계약 3.2절의 R 열 변경).

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S7. GitHub App 사용자 토큰의 `GET /user`

| 칸 | 내용 |
|---|---|
| 확인할 것 | 저장소 권한이 없는 학습자 계정이 device flow로 받은 GitHub App 사용자 토큰(`ghu_`)으로 `GET /user`가 되는지. 같은 토큰으로 운영자 리포가 보이지 않는지. |
| 계약 위치 | 계획 v2 1.15절, 3.16절 처리 순서 2, 7.13절 S7. 계약 18.2절 S7. |
| 기대 결과 | `GET /user`가 200이고 숫자 `id`가 있습니다. 같은 토큰으로 `GET /repos/$REPO`는 404입니다(권한 없음). 응답에 refresh 토큰과 만료 시간이 있습니다. |

**방법** (`LEARNER` 계정(소유자의 개인 계정)으로 로그인한 브라우저에서 승인합니다.)

1. device code를 요청합니다. `client_id`는 비밀이 아닙니다.

```bash
curl -sS -X POST https://github.com/login/device/code \
  -H "Accept: application/json" -d "client_id=$CLIENT_ID" > "$SPIKE_DIR/device.json"
jq '{verification_uri, user_code, expires_in, interval}' "$SPIKE_DIR/device.json"
jq -r .device_code "$SPIKE_DIR/device.json" > "$SPIKE_DIR/device_code.txt"
```

2. `LEARNER` 브라우저에서 `verification_uri`를 열고 `user_code`를 입력해 승인합니다.
3. 토큰을 받습니다. 승인 전에는 `authorization_pending`이 오므로 `interval`초 간격으로 반복합니다. 응답은 파일에만 저장하고 화면에 찍지 않습니다.

```bash
curl -sS -X POST https://github.com/login/oauth/access_token \
  -H "Accept: application/json" \
  -d "client_id=$CLIENT_ID" \
  --data-urlencode "device_code@$SPIKE_DIR/device_code.txt" \
  -d "grant_type=urn:ietf:params:oauth:grant-type:device_code" > "$SPIKE_DIR/learner_tokens.json"
jq '{token_type, scope, expires_in, refresh_token_expires_in, has_access: has("access_token"), has_refresh: has("refresh_token"), error}' "$SPIKE_DIR/learner_tokens.json"
```

4. 사용자 토큰으로 호출합니다.

```bash
authhdr learner "$(jq -r .access_token "$SPIKE_DIR/learner_tokens.json")"
curl -sS -D - -o "$SPIKE_DIR/s7-user.json" -H @"$SPIKE_DIR/learner.hdr" -H "$ACCEPT" -H "$APIVER" \
  https://api.github.com/user | grep -iE '^(HTTP|x-oauth|x-accepted|x-ratelimit-limit)'
jq '{id, login, type}' "$SPIKE_DIR/s7-user.json"
curl -sS -o /dev/null -w 'repo status=%{http_code}\n' -H @"$SPIKE_DIR/learner.hdr" -H "$ACCEPT" \
  "https://api.github.com/repos/$REPO"
```

**관찰해 기록할 값**: 토큰 접두사와 길이, `expires_in`(8시간이면 28800), `refresh_token_expires_in`, `scope` 값, `GET /user`의 상태와 `id`, 리포 조회의 상태 코드, `Only on this account` 설정에서 막혔는지.

**불일치일 때 대안 후보(미검증)**: `GET /user`가 막히면 Account permissions에서 필요한 최소 권한을 찾아 기록합니다. 신원 확인을 릴레이가 하지 못하면 OAuth App 방식과 비교해 계약 11.4절을 다시 씁니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S9. refresh 회전과 동시 refresh 잠금

| 칸 | 내용 |
|---|---|
| 확인할 것 | refresh 토큰이 1회용인지(회전). 같은 refresh 토큰으로 동시에 두 번 요청하면 어떻게 되는지. 파일 잠금으로 이를 막을 수 있는지. device flow의 refresh에 client secret이 필요 없는지. |
| 계약 위치 | 계획 v2 1.15절(refresh 규칙), 7.13절 S9(Phase 1 spike, Phase 4 시험). 위임 결정 7. |
| 기대 결과 | refresh 응답이 새 access와 새 refresh 토큰을 줍니다. 옛 refresh 토큰을 다시 쓰면 `bad_refresh_token`입니다. 동시 요청 중 하나만 성공하거나 둘 다 실패합니다. 잠금을 쓰면 두 번째 프로세스가 새 토큰을 읽어 쓰고 refresh를 다시 하지 않습니다. secret 없이 됩니다. |

**방법** (S7에서 받은 `learner_tokens.json`을 씁니다.)

1. 회전을 확인합니다.

```bash
cp "$SPIKE_DIR/learner_tokens.json" "$SPIKE_DIR/old_tokens.json"
jq -r .refresh_token "$SPIKE_DIR/old_tokens.json" > "$SPIKE_DIR/old_refresh.txt"
curl -sS -X POST https://github.com/login/oauth/access_token -H "Accept: application/json" \
  -d "client_id=$CLIENT_ID" -d "grant_type=refresh_token" \
  --data-urlencode "refresh_token@$SPIKE_DIR/old_refresh.txt" > "$SPIKE_DIR/new_tokens.json"
jq '{error, error_description, expires_in, has_access: has("access_token"),
     refresh_changed: (.refresh_token != null)}' "$SPIKE_DIR/new_tokens.json"
```

2. 옛 refresh 토큰을 한 번 더 보냅니다. `bad_refresh_token`이 기대값입니다. 이어서 옛 access 토큰이 아직 쓸 수 있는지(`GET /user`)도 기록합니다.
3. 동시 요청입니다. 새 refresh 토큰(`new_tokens.json`)으로 두 요청을 동시에 보냅니다.

```bash
jq -r .refresh_token "$SPIKE_DIR/new_tokens.json" > "$SPIKE_DIR/cur_refresh.txt"
for n in 1 2; do
  curl -sS -X POST https://github.com/login/oauth/access_token -H "Accept: application/json" \
    -d "client_id=$CLIENT_ID" -d "grant_type=refresh_token" \
    --data-urlencode "refresh_token@$SPIKE_DIR/cur_refresh.txt" \
    | jq -c '{n: '"$n"', error, ok: has("access_token")}' &
done; wait
```

성공이 하나뿐이면 성공한 쪽의 응답이 최신 쌍입니다. 응답을 놓쳤다면 그 계정은 다시 device flow로 로그인해야 합니다. 이것이 잠금과 "새 쌍을 먼저 저장"이 필요한 이유입니다. 응답 두 개가 모두 성공하면 그 사실과 두 refresh 토큰이 같은지 다른지를 기록합니다.

4. 잠금 시험입니다. 아래 스크립트를 `$SPIKE_DIR/s9_lock.py`로 저장해 터미널 두 개에서 동시에 실행합니다. 토큰 저장 파일은 `$SPIKE_DIR/learner_tokens.json`입니다. 한쪽이 refresh하는 동안 다른 쪽은 잠금을 기다렸다가 파일의 새 쌍을 읽고 refresh를 건너뛰어야 합니다.

```python
import fcntl
import json
import os
import time
import urllib.parse
import urllib.request

store = os.path.join(os.environ["SPIKE_DIR"], "learner_tokens.json")
started = time.time()
with open(store + ".lock", "a") as lock:
    fcntl.flock(lock, fcntl.LOCK_EX)  # 다른 프로세스가 refresh하는 동안 기다립니다
    with open(store) as handle:
        tokens = json.load(handle)
    if os.path.getmtime(store) > started:
        print("건너뜀: 다른 프로세스가 이미 refresh했습니다")
    else:
        body = urllib.parse.urlencode(
            {
                "client_id": os.environ["CLIENT_ID"],
                "grant_type": "refresh_token",
                "refresh_token": tokens["refresh_token"],
            }
        ).encode()
        request = urllib.request.Request(
            "https://github.com/login/oauth/access_token",
            data=body,
            headers={"Accept": "application/json"},
        )
        with urllib.request.urlopen(request) as response:
            fresh = json.load(response)
        if "access_token" not in fresh:
            raise SystemExit(f"refresh 실패: {fresh.get('error')}")
        tmp = store + ".tmp"
        with open(tmp, "w") as out:  # 새 쌍을 먼저 저장하고 바꿔 끼웁니다
            json.dump(fresh, out)
        os.replace(tmp, store)
        print("refresh 완료")
```

```bash
uv run --no-project python -I "$SPIKE_DIR/s9_lock.py" &
uv run --no-project python -I "$SPIKE_DIR/s9_lock.py"; wait
```

**관찰해 기록할 값**: 회전 여부, 옛 refresh의 오류 코드, 옛 access 토큰의 유효 여부, 동시 요청의 결과(성공 수), secret 없이 되는지, 잠금 시험에서 refresh가 한 번만 일어났는지. refresh와 push의 경쟁은 Phase 4(exit check 7)에서 시험하고 여기서는 하지 않습니다.

**불일치일 때 대안 후보(미검증)**: refresh에 secret이 필요하면 장치 앱이 secret을 가질 수 없으므로 refresh를 릴레이로 중계하는 방안을 비교합니다. 동시 refresh가 둘 다 성공하면 잠금을 단순화합니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S10. 토큰이 이 앱의 것인지 확인하는 endpoint

| 칸 | 내용 |
|---|---|
| 확인할 것 | 릴레이가 받은 토큰이 이 앱이 발급한 것인지 앱 자격(client_id와 client_secret)으로 확인할 수 있는 endpoint가 `ghu_` 토큰에서 동작하는지. 다른 앱이 발급한 토큰을 `GET /user`만으로 걸러내지 못하는지. |
| 계약 위치 | 계획 v2 3.16절 처리 순서 1(추측: `GET /user`만으로는 못 거름), 7.13절 S10, 계약 18.2절 S10. |
| 기대 결과 | `POST /applications/{client_id}/token`이 이 앱의 `ghu_` 토큰에 200과 `app.client_id`(자기 앱)와 `user.id`를 줍니다. 다른 앱의 토큰이나 폐기된 토큰에는 404입니다. 다른 앱의 토큰에도 `GET /user`는 200이므로 `GET /user`만으로는 걸러지지 않습니다. |

**방법**

1. 이 앱의 사용자 토큰을 확인합니다. client secret은 `app.curlrc`로만 넘깁니다.

```bash
jq -r .access_token "$SPIKE_DIR/learner_tokens.json" > "$SPIKE_DIR/s10-token.txt"
curl -sS -K "$SPIKE_DIR/app.curlrc" -X POST -H "$ACCEPT" -H "$APIVER" \
  --data-urlencode "access_token@$SPIKE_DIR/s10-token.txt" \
  -o "$SPIKE_DIR/s10.json" -w 'status=%{http_code}\n' \
  "https://api.github.com/applications/$CLIENT_ID/token"
jq '{app_client_id: .app.client_id, user_id: .user.id, message}' "$SPIKE_DIR/s10.json"
```

응답 본문에는 토큰 값이 들어 있으므로 `s10.json`을 통째로 화면에 찍거나 붙이지 않습니다. 증거에는 위 `jq` 출력과 상태 코드만 옮깁니다.

2. 다른 앱이 발급한 토큰을 만듭니다. `gh auth token`이 주는 `gho_` 토큰이 gh CLI 앱의 것입니다. `OPS`의 `GH_CONFIG_DIR` 로그인에서 꺼내 같은 요청을 보냅니다. 두 호출의 상태 코드를 비교합니다.

```bash
gh auth token > "$SPIKE_DIR/s10-foreign.txt"
curl -sS -K "$SPIKE_DIR/app.curlrc" -X POST -H "$ACCEPT" -H "$APIVER" \
  --data-urlencode "access_token@$SPIKE_DIR/s10-foreign.txt" \
  -o /dev/null -w 'foreign status=%{http_code}\n' \
  "https://api.github.com/applications/$CLIENT_ID/token"
authhdr foreign "$(cat "$SPIKE_DIR/s10-foreign.txt")"
curl -sS -o /dev/null -w 'GET /user with foreign token status=%{http_code}\n' \
  -H @"$SPIKE_DIR/foreign.hdr" -H "$ACCEPT" https://api.github.com/user
```

3. 만료되었거나 폐기된 토큰에서의 상태 코드를 기록합니다. S9의 옛 access 토큰(회전 뒤)을 쓸 수 있습니다.

**관찰해 기록할 값**: 세 경우(이 앱의 토큰, 다른 앱의 토큰, 폐기된 토큰)의 상태 코드, `app.client_id` 일치 여부, `GET /user`가 다른 앱 토큰에도 200인지, endpoint 호출이 요청 한도를 얼마나 쓰는지(`x-ratelimit-*` 헤더).

**불일치일 때 대안 후보(미검증)**: 이 endpoint가 `ghu_`를 받지 않으면 로그인 직후 한 번만 다른 방법으로 검증하고 릴레이가 자체 세션 토큰을 발급하는 방안을 비교합니다. 릴레이가 client secret을 보관해야 하는 부담(RK-06)도 함께 기록합니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S11. 설치 토큰 commit과 `main` 병합, secondary rate limit

| 칸 | 내용 |
|---|---|
| 확인할 것 | (가) 설치 토큰으로 `learner/<id>` 브랜치에 commit하고 `main`에 `git merge --no-ff`로 병합해 push할 수 있는지. 무료 비공개 리포에서 branch protection 없이 동작하는지. (나) 학습자 수를 늘려 가며 한 번의 배치 push로 여러 브랜치를 갱신할 때 secondary rate limit에 닿는 지점. |
| 계약 위치 | 계획 v2 3.16절 처리 순서 5-8과 구현 요건 1, 4, 7, 9. 7.13절 S11. 계약 11.3절, 11.4절. |
| 기대 결과 | (가) 브랜치 push와 `main` 병합 push가 성공하고 `main`의 이전 tip이 새 `main`의 조상입니다. `main`이 움직여 push가 거절되면 fetch 뒤 병합을 다시 해서 성공합니다. (나) 요청 사이 1초 이상, flush마다 push 1회로 한도에 닿지 않습니다. 첫 실패 지점을 기록합니다. |

**방법**

(가) 기능 확인

```bash
mint_installation_token
cd "$SPIKE_DIR/work"
git config user.name "sunreeview-spike[bot]" && git config user.email "spike@example.invalid"
with_inst_token git fetch origin
OLD_MAIN="$(git rev-parse origin/main)"

git switch -q -C learner/spike-1 origin/main
mkdir -p learners/spike-1/events/d-spike
printf '{"t":"rev","n":1}\n' >> learners/spike-1/events/d-spike/2026-12.jsonl
git add -A && git commit -q -m "spike: learner 1"
with_inst_token git push origin learner/spike-1

git switch -q main && git reset -q --hard origin/main
git merge --no-ff -m "spike: merge learner 1" learner/spike-1
with_inst_token git push origin main
git merge-base --is-ancestor "$OLD_MAIN" origin/main && echo "main 이력 보존"
git log --oneline --graph -5
```

push 거절 시험입니다. 다른 clone에서 `main`을 먼저 한 번 push한 뒤, 위 병합 push를 다시 시도해 거절되는지, `fetch`와 병합을 다시 하면 성공하는지 기록합니다. 거절 메시지 첫 줄도 적습니다.

(나) 학습자 수별 측정입니다. N을 1, 5, 10, 25, 50으로 바꿔 가며 실행하고 표를 채웁니다.

```bash
N=10
refspecs=()
for i in $(seq 1 "$N"); do
  git switch -q -C "learner/spike-$i" origin/main
  mkdir -p "learners/spike-$i/events/d-spike"
  printf '{"t":"rev","n":%d}\n' "$RANDOM" >> "learners/spike-$i/events/d-spike/2026-12.jsonl"
  git add -A && git commit -q -m "spike: learner $i"
  refspecs+=("learner/spike-$i")
done
time with_inst_token git push --force origin "${refspecs[@]}" 2>&1 | tail -5
```

같은 N으로 flush 간격(60초, 15초, 5초)을 바꿔 5분씩 반복하고, 각 실행의 push 횟수와 실패 횟수를 기록합니다. 실패하면 오류 메시지 전문, `Retry-After` 값, 실패 시각을 적습니다.

| N(학습자 수) | flush 간격(초) | 실행 시간(분) | push 횟수 | 실패 횟수 | 첫 실패 메시지 | 비고 |
|---|---|---|---|---|---|---|
| 1 | 60 | 5 |  |  |  |  |
| 5 | 60 | 5 |  |  |  |  |
| 10 | 60 | 5 |  |  |  |  |
| 25 | 60 | 5 |  |  |  |  |
| 50 | 15 | 5 |  |  |  |  |

**관찰해 기록할 값**: (가)의 각 단계 성공 여부와 커밋 작성자 표시, 설치 토큰 만료 시각(약 1시간), 거절 뒤 복구 여부. (나)의 표와 `GET /rate_limit`의 `resources.core` 값.

**불일치일 때 대안 후보(미검증)**: flush 간격을 늘리거나 N이 큰 경우 큐 처리량을 제한합니다. `learner/<id>` 브랜치를 쓰지 않고 학습자별 파일을 `main`에 직접 commit하는 구조도 비교합니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### K6. 요청 종류별 content-generating 한도

| 칸 | 내용 |
|---|---|
| 확인할 것 | blob, tree, commit, ref 갱신, merge 요청이 각각 "content-generating"으로 세어지는지, 그리고 `git push` 1회는 몇 건으로 세어지는지. 한도가 분당과 시간당 어디에서 걸리는지. |
| 계약 위치 | 계약 18.2절 K6, 11.3절의 계산(`F + 4`건, 시간당 500건 가정), 계획 v2 7.13절 K6, 위험 RK-10(분당 80회, 시간당 500회라고 적었지만 세는 방식은 비공개). |
| 기대 결과 | 계약은 다섯 종류가 모두 센다고 가정합니다. 이 가정이 맞으면 REST로 동기화마다 commit을 만드는 방식이 한도에 막히고, 기준선인 서버 clone과 배치 push가 정당합니다. 배치 push 1회는 요청 1건으로 세어집니다. |

**방법** (기본 가정이 틀릴 수 있으므로 종류별로 따로, 같은 속도로 측정합니다. 이 시험은 임시 앱의 요청 한도를 일부러 건드립니다. 마지막에 하고 시간 간격을 둡니다.)

1. 준비합니다. 기준 commit과 빈 tree를 만들어 둡니다.

```bash
mint_installation_token
API="https://api.github.com/repos/$REPO"
BASE="$(curl -sS -H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" "$API/git/ref/heads/main" | jq -r .object.sha)"
TREE="$(curl -sS -H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" "$API/git/commits/$BASE" | jq -r .tree.sha)"
printf '{"content":"k6","encoding":"utf-8"}' > "$SPIKE_DIR/k6-blob.json"
printf '{"message":"k6","tree":"%s","parents":["%s"]}' "$TREE" "$BASE" > "$SPIKE_DIR/k6-commit.json"
```

2. 종류별로 1초에 1건씩 보내며 처음 403 또는 429가 나올 때까지 셉니다(최대 120건). 설치 토큰은 약 1시간 뒤 만료되므로 만료되면 다시 발급합니다.

```bash
probe() {  # probe <이름> <최대 횟수> <간격 초> <curl 인수...>
  local name=$1 max=$2 gap=$3 i code; shift 3
  for i in $(seq 1 "$max"); do
    code=$(curl -sS -o "$SPIKE_DIR/k6.body" -D "$SPIKE_DIR/k6.head" -w '%{http_code}' "$@")
    printf '%s %s %s\n' "$name" "$i" "$code" >> "$SPIKE_DIR/k6.log"
    case $code in
      403|429)
        echo "$name: ${i}번째에서 $code"
        grep -iE '^(retry-after|x-ratelimit-[a-z-]+):' "$SPIKE_DIR/k6.head"
        jq -r .message "$SPIKE_DIR/k6.body"; return ;;
    esac
    sleep "$gap"
  done
  echo "$name: ${max}건 모두 통과"
}
H=(-H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" -H "$APIVER")
probe blob   120 1 -X POST "${H[@]}" --data @"$SPIKE_DIR/k6-blob.json"   "$API/git/blobs"
probe commit 120 1 -X POST "${H[@]}" --data @"$SPIKE_DIR/k6-commit.json" "$API/git/commits"
probe read   120 1 "${H[@]}" "$API/git/ref/heads/main"          # 대조군: 읽기
```

3. tree, ref 갱신(`PATCH $API/git/refs/heads/k6`, 본문 `{"sha":"<commit>","force":true}`), merge(`POST $API/merges`, 본문 `{"base":"k6-base","head":"k6-head"}`)도 같은 `probe`로 측정합니다. merge는 매번 새 commit이 생기도록 head를 앞으로 옮긴 뒤 호출합니다. 병합할 것이 없다는 응답(204)은 센 것으로 보지 않고 따로 적습니다.
4. 서로 다른 종류를 섞어 보내 합산되는지(예: 60건과 60건) 확인하고, 한도에 닿은 뒤 복구까지 걸린 시간을 기록합니다.
5. `git push`는 S11의 배치 push를 이용해 기록합니다. 브랜치 1개 갱신과 50개 갱신이 모두 요청 한 번으로 보이는지, 한도 헤더가 줄어드는지 봅니다.

| 종류 | 통과한 건수 | 처음 막힌 상태 코드 | 메시지와 Retry-After | 비고 |
|---|---|---|---|---|
| blob 생성 |  |  |  |  |
| tree 생성 |  |  |  |  |
| commit 생성 |  |  |  |  |
| ref 갱신 |  |  |  |  |
| merge |  |  |  |  |
| 읽기(대조군) |  |  |  |  |
| `git push` 1회(브랜치 1개) |  |  |  |  |
| `git push` 1회(브랜치 50개) |  |  |  |  |

**관찰해 기록할 값**: 위 표, 합산 여부, 복구 시간, 한도가 설치 토큰 단위인지 앱 단위인지(가능하면 `LEARNER`의 사용자 토큰으로도 같은 호출을 시도).

**불일치일 때 대안 후보(미검증)**: 일부 종류가 세어지지 않으면 계약 11.3절의 계산을 고칩니다. push가 요청 여러 건으로 세어지면 flush 간격과 한 번에 올리는 학습자 수를 줄입니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### K12. 비공개 덱 archive의 크기 한도와 시간

| 칸 | 내용 |
|---|---|
| 확인할 것 | 비공개 덱 저장소의 archive가 덱 크기별로 얼마나 걸리고 어디서 막히는지. Phase 1에서는 작은 덱까지 확인하고, 큰 덱은 Phase 4에서 합니다. |
| 계약 위치 | 계약 18.2절 K12, 3.2절(미검증: 큰 덱의 tarball 크기와 전송 시간), 계획 v2 7.13절 K12(Phase 1 작은 덱, Phase 4 큰 덱). S2와 함께 합니다. |
| 기대 결과 | 작은 덱(수 MB에서 수십 MB)의 archive가 성공하고 시간과 크기가 기록됩니다. 릴레이가 메모리에 다 올리지 않고 스트리밍할 수 있는지도 기록합니다. |

**방법** (S2가 `확인` 또는 `불일치`로 끝난 뒤에 합니다.)

1. 크기별 덱을 별도 브랜치에 만듭니다. 합성 데이터만 씁니다. 파일 하나는 50 MB 이하로 나눕니다(GitHub는 100 MB 파일을 거부하고 50 MB부터 경고합니다. 이 숫자는 확인하지 않았습니다). `main`에는 올리지 않습니다.

```bash
cd "$SPIKE_DIR/work"
for size in 5 25 100; do          # MB
  git switch -q -C "deck-${size}mb" origin/main
  mkdir -p "decks/big-${size}mb"
  n=$(( (size + 24) / 25 )); per=$(( size / n ))
  for k in $(seq 1 "$n"); do
    head -c $(( per * 1024 * 1024 )) /dev/urandom > "decks/big-${size}mb/media-$k.bin"
  done
  git add -A && git commit -q -m "spike: deck ${size}MB"
  with_inst_token git push origin "deck-${size}mb"
done
```

2. 브랜치마다 S2의 archive 명령을 실행해 상태 코드, 크기, 시간을 기록합니다. 각 크기를 3번씩 재고 중앙값을 적습니다. 압축되지 않는 난수 파일이라 가장 불리한 경우입니다.

```bash
for size in 5 25 100; do
  for run in 1 2 3; do
    curl -sS -L -o "$SPIKE_DIR/k12-$size.tar.gz" \
      -w "size=${size}MB run=$run status=%{http_code} bytes=%{size_download} time=%{time_total}s\n" \
      -H @"$SPIKE_DIR/inst.hdr" -H "$ACCEPT" -H "$APIVER" \
      "https://api.github.com/repos/$REPO/tarball/deck-${size}mb"
  done
done
```

| 덱 크기 | 실행 | 상태 | 받은 크기 | 시간(초) | 비고 |
|---|---|---|---|---|---|
| 5 MB | 1, 2, 3 |  |  |  |  |
| 25 MB | 1, 2, 3 |  |  |  |  |
| 100 MB | 1, 2, 3 |  |  |  |  |

3. 큰 덱(수백 MB 이상)은 이 spike의 범위가 아닙니다. 증거 칸에 "큰 덱은 Phase 4로 이월"이라고 적고, 한도가 보이면 그 값을 함께 적습니다. 이 항목의 `확인`은 작은 덱에 한해서입니다.

**관찰해 기록할 값**: 위 표, 리디렉션 여부, 응답이 `Content-Length`를 주는지, 시간이 크기에 비례하는지.

**불일치일 때 대안 후보(미검증)**: 작은 덱에서도 느리거나 막히면 릴레이가 `git clone --depth 1`로 서버 clone을 캐시하고 변경분만 전달합니다. 비공개 덱의 크기에 상한을 두고 안내합니다.

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

## 3. 종합

모든 항목의 결과가 정해지면 이 절을 채웁니다. 검사 스크립트는 이 절을 읽지 않습니다.

| 항목 | 결과 | 계약 변경 필요 여부 | 담당 | 반영 위치 |
|---|---|---|---|---|
| S1 |  |  |  |  |
| S2 |  |  |  |  |
| S7 |  |  |  |  |
| S9 |  |  |  |  |
| S10 |  |  |  |  |
| S11 |  |  |  |  |
| K6 |  |  |  |  |
| K12 |  |  |  |  |

`불일치(대안 기록)`가 있으면 계약 14.2절의 절차로 계약과 계획을 고칩니다. 불일치가 프로필 R 전체를 막는다고 판단되면 소유자가 프로필 선택을 다시 검토합니다(계획 v2 7.6절의 실패 경로 e12, e13). 이 결정은 이 문서가 하지 않습니다.
