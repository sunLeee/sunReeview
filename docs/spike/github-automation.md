# GitHub 계약 spike 자동화 도구

이 문서는 `docs/spike/github-contract.md`의 프로필 R 항목 8개(S1, S2, S7, S9, S10, S11, K6, K12)를 명령 몇 개로 돌리는 Python 도구의 사용법과 내부 계약입니다. 도구는 `scripts/spike_github/`에 있고 시험은 `tests/spike_github/`에 있습니다. 표준 라이브러리만 씁니다. 서명은 `openssl` 명령을, git push는 `git` 명령을 부릅니다.

## 1. 목적

- `github-contract.md`의 셸 예시를 대체합니다. 같은 요청을 같은 순서로 보내고, 관찰한 값을 증거 JSON으로 남깁니다.
- 증거 JSON은 판정을 제안할 뿐입니다. `github-contract.md`의 `- 결과:` 줄은 소유자가 증거를 읽고 직접 적습니다.
- 도구는 임시 GitHub 계정 2개와 임시 GitHub App이 준비된 뒤에 소유자가 돌립니다. 준비 절차(계정, 비공개 리포, App 등록, 개인 키)는 계약 문서 1절 그대로입니다.
- 이 도구를 만든 쪽은 실제 GitHub 서버에 요청을 보내지 않았습니다. 시험과 실행 확인은 `127.0.0.1`의 가짜 서버로만 했습니다. 실제 응답 형식이 다르면 증거 JSON의 `observed`를 기준으로 계약 문서를 고칩니다.

## 2. 안전 가드

위험한 동작은 기본이 dry-run입니다. `--run`을 줘도 아래 조건을 모두 만족해야 실제로 실행합니다. 검사는 `core.require_safe_to_run(cfg, *, probe=False)` 하나에 모여 있고, 어긴 조건은 한꺼번에 알려 줍니다.

| 조건 | 내용 | 어기면 |
|---|---|---|
| 확인 변수 | 환경 변수 `SPIKE_CONFIRM_TEMPORARY`가 정확히 `yes` | 거부 |
| 임시 리포 이름 | 정규식 `^[A-Za-z0-9-]+/sunreeview-spike[A-Za-z0-9._-]*$`와 전체 일치 | 거부 |
| 프로젝트 리포 제외 | 리포가 `sunLeee/sunReeview`가 아님(대소문자 무시) | 거부 |
| 작업 디렉터리 | `SPIKE_DIR`이 절대 경로이고, 존재하는 디렉터리이며, 소유자가 현재 사용자이고, 권한이 정확히 0700이며, 이 저장소 밖(저장소를 품고 있어도 안 됨, 심볼릭 링크는 실제 위치로 판단) | 거부 |
| 서버 주소 | `--api-base`는 `http://127.0.0.1[:포트]`, `http://localhost[:포트]`, 기본값 `https://api.github.com`만 허용. 사용자 정보(`user:pw@`)와 `127.0.0.1.evil.example` 같은 이름은 거부 | 거부 |
| 주소 혼합 금지 | 가짜 서버 주소와 실제 GitHub 주소를 섞지 않음. `--api-base`가 로컬이면 `--web-base`와 `--git-base`도 같은 주소가 기본입니다 | 거부 |
| 비밀값 파일 | `--secret-file`과 `--app-key-file`은 절대 경로, 저장소 밖, 권한 0600 | 거부 |
| K6 추가 조건 | `--allow-rate-limit-probe` | K6만 거부, `all`에서는 항상 건너뜀 |

토큰 취급 규칙입니다.

- 토큰, 개인 키, client secret은 명령행 인수로 받지 않습니다. `--token`, `--password`, `--client-secret`처럼 비밀값 이름이 들어간 옵션은 만들지 않았고, 쓰면 값을 출력하지 않고 거부합니다. 토큰이나 JWT, 개인 키 모양의 인수도 거부합니다.
- 비밀값은 `--secret-env 이름=환경변수이름` 또는 `--secret-file 이름=0600파일경로`로만 넘깁니다. 도구는 값을 메모리에만 두고, 읽는 즉시 "가려야 할 값"으로 등록합니다.
- 로그, 증거 JSON, 오류 메시지에서 토큰은 접두사 4글자와 길이(`xxxx***(len=40)`)로만 남깁니다. 12자보다 짧은 값은 길이만 남깁니다. `Authorization` 헤더와 `curl -v` 식 출력은 남기지 않습니다.
- 증거를 파일로 쓰기 직전에 가리기를 강제하고, 쓸 글자에 등록된 비밀값이나 토큰, JWT, 개인 키 모양이 남아 있으면 쓰지 않고 멈춥니다.
- git에는 토큰을 URL이나 `.git/config`에 넣지 않고 호출 1회의 환경 변수(`GIT_CONFIG_COUNT` 방식, 계약 문서 1.4절과 같음)로만 줍니다.
- HTTP 요청에는 재시도가 없고 타임아웃이 반드시 있습니다(기본 30초, `--timeout`). 리디렉션은 기본으로 따라가지 않습니다. 따라갈 때는 호스트가 바뀌면 인증 헤더를 빼고, 가짜 서버 클라이언트는 로컬이 아닌 주소로 가지 않습니다.

## 3. 사용법

항상 dry-run으로 먼저 봅니다. dry-run은 요청도 파일 쓰기도 하지 않고, 항목별 계획과 `--run`이 아직 거부할 조건을 출력합니다.

```bash
# 저장소 루트에서. 0700 임시 디렉터리를 저장소 밖에 만듭니다.
export SPIKE_DIR="$HOME/.sunreeview-spike"; mkdir -p -m 700 "$SPIKE_DIR"
chmod 700 "$SPIKE_DIR"

# 1. 계획만 봅니다(기본이 dry-run입니다).
uv run python -m scripts.spike_github all --repo "OPS계정/sunreeview-spike" \
  --client-id "<Client ID>" --installation-id "<installation id>"
```

실제로 돌리려면 확인 변수와 비밀값 경로를 갖추고 `--run`을 줍니다. 값은 자리표시자입니다.

```bash
export SPIKE_CONFIRM_TEMPORARY=yes
export SPIKE_REPO="OPS계정/sunreeview-spike"
export SPIKE_CLIENT_ID="<Client ID>"
export SPIKE_INSTALLATION_ID="<installation id>"
# $SPIKE_DIR/app-key.pem (0600)에 App 개인 키를 둡니다. 계약 문서 1.3절.

uv run python -m scripts.spike_github s7 --run \
  --secret-file client-secret="$SPIKE_DIR/app.curlrc"
uv run python -m scripts.spike_github status
```

`<항목>`은 `s1`, `s2`, `s7`, `s9`, `s10`, `s11`, `k6`, `k12`, `all`, `status`, `report` 중 하나입니다.

| 항목 | 동작 |
|---|---|
| `all` | 계약 문서 1.6절의 순서(S7, S10, S9 / S2, K12 / S1 / S11 / K6)로 실행합니다. K6은 `all`에서 실행하지 않습니다. S11이 방금 요청 횟수를 써 버려 측정이 흐려지기 때문입니다. `--allow-rate-limit-probe`가 없으면 "건너뜁니다"라고, 있으면 "한 시간쯤 뒤에 따로 돌리라"고 출력합니다. 한 항목이 오류로 멈춰도 나머지는 계속하고 오류는 그 항목의 증거에 `미확인`으로 남깁니다. |
| `status` | `$SPIKE_DIR/evidence/`를 읽어 8개 항목의 상태(증거 유무, 제안 판정, 성공한 판정 단계 수, 끝난 시각)를 표로 보여 줍니다. 파일을 쓰지 않습니다. |
| `report` | 증거 JSON을 읽어 계약 문서에 옮길 제안을 미리 보여 주거나(`--write` 없음) 문서에 적습니다. 네트워크와 인증이 필요 없고 옵션이 따로 있습니다. 아래 "증거를 계약 문서에 옮기기" 절을 봅니다. 종료 코드는 0, 2, 3만 씁니다. |

공통 옵션입니다.

| 옵션 | 뜻 |
|---|---|
| `--dry-run` / `--run` | 계획만(기본) / 실제 실행. 둘 중 하나만 줍니다. |
| `--api-base URL` | 기본 `https://api.github.com`. 가짜 서버 시험에는 `http://127.0.0.1:포트`. |
| `--web-base URL`, `--git-base URL` | device flow 주소, git 원격 주소. `--api-base`가 로컬이면 같은 주소가 기본입니다. |
| `--repo 소유자/이름` | 임시 리포. 환경 변수 `SPIKE_REPO`(또는 `REPO`)로도 줍니다. |
| `--client-id`, `--app-id`, `--installation-id`, `--ops-login`, `--learner-login` | App 식별자와 계정 이름(비밀이 아닙니다). 환경 변수 `SPIKE_CLIENT_ID`/`CLIENT_ID` 등으로도 줍니다. |
| `--app-key-file PATH` | App 개인 키. 기본 `$SPIKE_DIR/app-key.pem`. |
| `--secret-env 이름=ENVVAR`, `--secret-file 이름=PATH` | 비밀값의 출처. 이름은 소문자와 `-`(예: `learner-token`, `client-secret`). 항목이 쓰는 이름은 3절 아래 "항목별 사용법"에 있습니다. |
| `--allow-rate-limit-probe` | K6(요청 한도를 일부러 건드림)을 허용합니다. |
| `--timeout 초` | HTTP 타임아웃. 기본 30. |

종료 코드입니다.

| 코드 | 뜻 |
|---|---|
| 0 | 실행한 항목이 모두 `확인`을 제안했습니다(dry-run과 `status`도 0). |
| 1 | 끝났지만 `확인`이 아닌 제안(`불일치(대안 기록)` 또는 `미확인`)이 있습니다. |
| 2 | 명령행 형식 오류(argparse). |
| 3 | 안전 가드나 설정 검사가 거부했습니다. 아무것도 보내지 않았습니다. |
| 4 | 항목 모듈을 불러오지 못했거나 실행 중 오류가 났습니다. |

시험은 `uv run pytest tests/spike_github -q`로 돕니다.

## 4. 모듈 계약

항목 이름과 모듈의 대응은 `core.ITEM_MODULES`에 있습니다.

| 항목 | 모듈 |
|---|---|
| s1, s2, k12 | `scripts/spike_github/s_git.py` |
| s7, s9, s10 | `scripts/spike_github/s_user.py` |
| s11, k6 | `scripts/spike_github/s_commit.py` |

모듈은 지연 import합니다. 그 모듈의 항목을 요청했을 때만 불러옵니다. 각 모듈은 자기 항목마다(`<item>`은 소문자 항목 이름, 예: `s10`, `k12`) 다음 두 함수를 제공해야 합니다.

```python
def run_<item>(cfg: SpikeConfig, ctx: RunContext) -> EvidenceResult: ...
def describe_<item>() -> str: ...
```

규칙입니다.

1. `describe_<item>()`은 dry-run에서 출력할 계획(한국어 평문)을 돌려줍니다. 인수가 없고, 네트워크와 디스크에 접근하지 않습니다.
2. `run_<item>(cfg, ctx)`는 `require_safe_to_run`을 통과한 뒤에만 불립니다. GitHub에는 `ctx.api_client()`, `ctx.web_client()`, `ctx.git()`으로만 접근합니다. 다른 방법으로 네트워크를 쓰지 않습니다.
3. 함수는 `EvidenceResult`를 돌려줍니다. 관찰마다 `result.add_step(...)`(HTTP 응답이면 `result.add_response(...)`)을 부르고, 끝에서 `result.finish()`로 기본 규칙의 `verdict_suggestion`을 정하거나 직접 정합니다. 판정에 쓰지 않고 기록만 하는 단계(예: S1 변형 B)는 `ok=None`으로 둡니다.
4. 증거 파일은 모듈이 쓰지 않습니다. CLI가 `EvidenceRecorder`로 씁니다. 모듈은 비밀값을 출력하거나 `notes`에 직접 넣지 않습니다(넣어도 가려지지만 습관으로 막습니다).
5. 모듈이 읽는 비밀값은 `ctx.secret("이름")`이 돌려줍니다(`--secret-env`나 `--secret-file`로 받은 것). 읽은 값은 자동으로 가릴 값에 등록됩니다.
6. 항목 전용 옵션이 필요하면 모듈에 선택 함수 `add_arguments(parser)`를 둡니다. 옵션 이름은 항목 이름으로 시작합니다(`--s11-counts`). `all`이 여러 모듈의 옵션을 합치기 때문입니다. 값은 `cfg.options`에 `dest` 이름으로 들어옵니다. 알 수 없는 옵션은 오류(종료 코드 2)입니다.
7. 임시 파일은 `ctx.work_dir("s1")`이 주는 `$SPIKE_DIR` 아래 0700 디렉터리에 둡니다. 시계는 `ctx.now()`, 대기는 `ctx.sleep(초)`를 써서 시험에서 바꿀 수 있게 합니다.

공용 핵심 모듈 `scripts/spike_github/core.py`의 공개 이름은 `__all__`에 있습니다. 항목 모듈이 자주 쓰는 것입니다.

| 이름 | 용도 |
|---|---|
| `SpikeConfig` | 설정(값만 있고 비밀값은 없습니다). `cfg.repo`, `cfg.api_base`, `cfg.repo_git_url`, `cfg.client_id`, `cfg.installation_id`, `cfg.options` 등 |
| `RunContext` | `api_client()`, `web_client()`, `secret(이름)`, `work_dir(접두사)`, `app_jwt()`, `installation_token(permissions=, repositories=)`, `git(args, cwd=, token=)`, `info(메시지)`, `now()`, `sleep()` |
| `HttpClient.request(method, 경로, json_body=, form=, data=, params=, headers=, token=, basic_auth=, timeout=, max_redirects=, stream_to=)` | `HttpResponse`를 돌려줍니다. `status, headers, body = response`로 풀 수 있습니다. 헤더 이름은 소문자이고 `retry-after`와 `x-ratelimit-*`를 그대로 보존합니다. 본문은 JSON이면 해석한 값, 아니면 `bytes`입니다. 4xx와 5xx도 예외가 아니라 응답입니다. 연결 실패와 타임아웃만 `HttpError`입니다. |
| `EvidenceResult`, `Step` | 증거를 모으는 그릇. `suggest_verdict(steps)`가 기본 판정 규칙입니다(판정한 단계가 모두 ok면 `확인`, 하나라도 아니면 `불일치(대안 기록)`, 판정한 단계가 없으면 `미확인`). |
| `redact(obj)`, `redact_text(text)`, `redact_headers(h)`, `mask_token(v)`, `register_secret(v)` | 가리기 |
| `make_app_jwt(client_id, key_file, now=)` | GitHub App JWT(RS256, `iat`는 now-60, `exp`는 now+540, `iss`는 client id) |
| `mint_installation_token(api, installation_id, jwt, permissions=, repositories=)` | 설치 토큰 발급. `InstallationToken.token`은 `repr`에 나오지 않고 `summary()`는 가려진 값만 줍니다. |
| `with_installation_token_env(token, base_env=None)` | git 호출용 환경 변수 사본 |
| `run_git(args, cwd=, token=, timeout=)` | git 실행. 출력은 가려서 돌려줍니다. 인수에 토큰이나 `user:pw@` URL이 있으면 거부합니다. |
| `require_safe_to_run(cfg, probe=False)`, `check_safety(cfg, probe=False)` | 안전 가드(예외 / 문제 목록) |

## 5. 증거 JSON 형식

실행한 항목마다 `$SPIKE_DIR/evidence/<항목>.json`(소문자, 예: `s10.json`, `k12.json`)을 씁니다. 파일 권한은 0600이고 같은 항목을 다시 돌리면 덮어씁니다. 임시 파일에 쓴 뒤 바꿔 끼우므로 쓰다 멈춘 파일이 남지 않습니다.

```json
{
  "item": "S7",
  "started": "2026-12-20T05:00:00Z",
  "finished": "2026-12-20T05:00:07Z",
  "steps": [
    {
      "name": "GET /user with the learner token",
      "request": {"method": "GET", "url": "https://api.github.com/user", "status": 200},
      "observed": {"id_present": true, "x-ratelimit-limit": "5000"},
      "expected": {"status": 200, "id_present": true},
      "ok": true
    }
  ],
  "verdict_suggestion": "확인",
  "notes": "자유 서술. 비밀값은 들어가지 않습니다."
}
```

| 필드 | 뜻 |
|---|---|
| `item` | 항목 이름(대문자). |
| `started`, `finished` | UTC 시각(ISO 8601, 초 단위). 시계는 주입할 수 있습니다. |
| `steps[].name` | 단계 이름. |
| `steps[].request` | `method`, `url`, `status`. URL에서 사용자 정보와 민감한 쿼리 값은 지웁니다. HTTP가 아닌 단계는 `method`에 `GIT`이나 `LOCAL`을 쓰고 `status`는 `null`입니다. |
| `steps[].observed` | 관찰한 값. 응답 전체가 아니라 필요한 필드만 담습니다. 429나 403에서는 `retry-after`와 `x-ratelimit-*`를 함께 담습니다. |
| `steps[].expected` | 계약이 기대한 값. |
| `steps[].ok` | `true`, `false`, 또는 판정에 쓰지 않는 단계의 `null`. |
| `verdict_suggestion` | `확인`, `불일치(대안 기록)`, `미확인` 중 하나. 제안일 뿐입니다. |
| `notes` | 설명. 큰 덱이 Phase 4로 이월된다는 식의 범위 설명도 여기에 씁니다. |

증거를 계약 문서에 옮기는 방법입니다.

1. `status`로 8개 항목이 모두 기록됐는지 봅니다.
2. `report`(옵션 없이)로 항목별 제안과 요약을 미리 봅니다. 아래 "report" 절을 봅니다.
3. 각 JSON의 `steps`와 `notes`를 읽고 `github-contract.md`의 해당 항목에 `- 결과:`, `- 증거:`, 불일치면 `- 대안:`을 소유자가 직접 적습니다. `report --write`는 `- 증거:`와 `- 결과(제안):`만 채우고 `- 결과:`는 건드리지 않습니다. 증거 칸에는 JSON 전체를 붙이지 않고 필요한 값만 옮깁니다.
4. 커밋 전에 `uv run python scripts/check_spike_report.py docs/spike/github-contract.md`와 계약 문서 1.2절의 `grep` 검사를 합니다.
5. 시험이 끝나면 계약 문서 1.5절대로 App, 리포, 계정, `$SPIKE_DIR`을 지웁니다. 증거 JSON도 `$SPIKE_DIR`에 있으므로 함께 지워지니, 필요한 값은 그 전에 옮깁니다.

## 항목별 사용법

### 소유자가 하는 순서

아래 순서대로 합니다. 사람이 직접 하는 일은 1~5, 7, 8, 9, 11, 12번입니다.

1. 임시 GitHub 계정 2개(`OPS`, `LEARNER`)를 만듭니다. 계약 문서 1.1절을 따릅니다.
2. `OPS`로 임시 GitHub App을 등록하고 개인 키, client secret, installation id를 받습니다. 계약 문서 1.3절을 따릅니다.
3. `OPS` 아래에 비공개 임시 리포 `sunreeview-spike`를 만들고 `main`에 합성 시험 데이터를 심습니다. 계약 문서 1.4절을 따릅니다.
4. 저장소 밖에 0700 디렉터리를 만들어 `SPIKE_DIR`로 정합니다. 개인 키는 `$SPIKE_DIR/app-key.pem`에, client secret 한 줄은 `$SPIKE_DIR/app.curlrc`에 0600으로 둡니다.
5. 환경 변수를 정합니다. `SPIKE_CONFIRM_TEMPORARY=yes`, `SPIKE_REPO`, `SPIKE_CLIENT_ID`, `SPIKE_INSTALLATION_ID`입니다. 계정 이름은 `SPIKE_OPS_LOGIN`, `SPIKE_LEARNER_LOGIN`에 둘 수 있습니다.
6. dry-run으로 계획과 거부 조건을 봅니다. `uv run python -m scripts.spike_github all`. 아무것도 보내지 않습니다.
7. `OPS`의 다른 앱 토큰(`gh auth token`)을 0600 파일에 둡니다. S10의 `foreign-token`으로 씁니다.
8. `uv run python -m scripts.spike_github all --run --secret-file client-secret=... --secret-file foreign-token=...`를 돌립니다. 맨 처음 S7이 주소와 코드를 stderr에 찍으면 `LEARNER` 브라우저에서 승인합니다.
9. 한 시간쯤 쉰 뒤 `... k6 --run --allow-rate-limit-probe`를 따로 돌립니다. `all`은 이 플래그가 있어도 K6을 건너뜁니다.
10. `uv run python -m scripts.spike_github status`로 8개 항목이 모두 기록됐는지 봅니다.
11. `uv run python -m scripts.spike_github report`로 미리 보고, 읽은 뒤 `report --write`로 증거와 제안 줄을 문서에 적습니다. `- 결과:` 줄은 소유자가 직접 적습니다.
12. `uv run python scripts/check_spike_report.py docs/spike/github-contract.md`를 돌리고 계약 문서 1.5절대로 정리합니다.

### 항목별 요약

예상 소요 시간은 모두 추측입니다. 실제 GitHub 서버에서 재 본 값이 아닙니다.

- **S7 (사용자 토큰).** `LEARNER`가 device flow로 받은 사용자 토큰으로 `GET /user`가 200이고 운영자 리포가 404인지 봅니다. 환경 변수는 `SPIKE_CLIENT_ID`, `SPIKE_REPO`뿐이고 비밀값은 없습니다. 추측입니다: 승인까지 2분 안팎입니다. 사람이 `LEARNER` 브라우저에서 주소를 열고 코드를 넣어야 합니다. App의 `Only on this account` 설정이 로그인을 막는지는 GitHub 화면에서 소유자가 봅니다.
- **S9 (refresh 회전과 잠금).** client secret 없이 refresh가 되는지, 옛 refresh가 거절되는지, 동시 refresh와 잠금이 안전한지 봅니다. S7이 먼저 돌아야 하고 비밀값은 없습니다. 추측입니다: 1분 안팎입니다. 손으로 할 일은 없습니다. 동시 refresh가 둘 다 실패하면 S7부터 다시 합니다.
- **S10 (토큰 소속 확인).** `POST /applications/{client_id}/token`이 이 앱의 토큰에는 200, 다른 앱 토큰과 폐기된 토큰에는 404인지 봅니다. `client-secret`이 필수이고 `foreign-token`이 없으면 `미확인`입니다. 추측입니다: 30초 안팎입니다. 손으로 할 일은 `app.curlrc`와 `gh auth token` 파일을 0600으로 만드는 것입니다.
- **S2 (archive 다운로드).** `contents: read` 설치 토큰으로 비공개 리포의 tarball을 branch와 sha로 받을 수 있는지 봅니다. `.git`이 없는지, 권한 없는 요청이 막히는지도 봅니다. `--client-id`, `--installation-id`, `--repo`와 `app-key.pem`이 필요합니다. 추측입니다: 1분 안팎입니다. 손으로 할 일은 없고 `main` 브랜치만 있으면 됩니다.
- **K12 (archive 크기와 시간).** 합성 덱을 여러 크기로 push하고 tarball을 받아 시간, 크기, 스트리밍 메모리를 잽니다. 환경 변수는 S2와 같습니다. 추측입니다: 기본값은 5분에서 15분입니다. 회선 속도에 따라 크게 다릅니다. 손으로 할 일은 없고, 오래 걸리면 `--k12-notes`와 `--k12-media-mb`를 줄입니다.
- **S1 (설치 토큰 push).** 설치 토큰으로 `git push`가 되는지, 틀린 토큰이 제한 시간 안에 거절되는지, 다른 ref가 안 바뀌는지 봅니다. 환경 변수는 S2와 같고 `ops-user-token`은 선택입니다. 추측입니다: 1분 안팎입니다. dulwich 경로는 `uv run --with 'dulwich~=1.2'`로 돌릴 때만 실행됩니다. 건너뛰면 git 명령 경로가 모두 통과해도 결과 후보는 `미확인`이고 `notes`가 `[dulwich 경로를 실행하지 못해 미확인]`으로 시작합니다.
- **S11 (commit과 병합).** API commit, `--no-ff` 병합, 낡은 push의 거절과 복구, 학습자 브랜치 N개의 일괄 push가 한도에 닿는지 봅니다. 환경 변수는 S2와 같습니다. 추측입니다: 기본값은 5분에서 10분입니다. 요청 사이에 1초씩 쉬기 때문입니다. 손으로 할 일은 없습니다.
- **K6 (요청 한도).** 요청 종류별로 처음 403이나 429가 나오는 지점과 `Retry-After`를 찾습니다. S11과 같은 환경 변수에 `--allow-rate-limit-probe`가 더 필요합니다. 추측입니다: 40분에서 1시간입니다. 종류마다 복구를 기다립니다. 손으로 할 일은 S11 뒤에 한 시간쯤 쉬는 것입니다. 앞 요청의 흔적이 남으면 push 측정에서 멈추기 때문입니다.


### S7, S9, S10 (사용자 토큰, `s_user.py`)

세 항목은 `LEARNER` 계정이 device flow로 받은 GitHub App 사용자 토큰을 같이 씁니다. 토큰은 `$SPIKE_DIR/learner_tokens.json`(0600)에만 저장합니다. 항목 순서는 S7, S10, S9를 권합니다(`all`의 순서와 같습니다). 세 항목 모두 `--client-id`(또는 `SPIKE_CLIENT_ID`)가 필요하고, S7은 `--repo`도 필요합니다.

| 항목 | 필요한 비밀값 | 하는 일 |
|---|---|---|
| S7 | 없음 | 사람이 브라우저에서 승인합니다. `--run`을 주면 `verification_uri`와 `user_code`를 stderr에 출력하고 승인될 때까지 `interval`초 간격으로 폴링합니다(`slow_down`이면 간격을 늘립니다). 받은 토큰을 저장한 뒤 `GET /user`(200과 숫자 `id`), `GET /repos/<REPO>`(404), 응답의 `refresh_token`과 `expires_in`을 확인합니다. `--s7-max-wait 초`로 기다리는 시간을 줄일 수 있습니다. |
| S9 | 없음(client secret을 보내지 않는 것이 시험입니다) | 저장한 토큰을 `old_tokens.json`(0600)에 복사하고 refresh 회전, 옛 refresh 재사용(`bad_refresh_token`), 동시 refresh 2건, 실제 프로세스 2개의 `fcntl.flock` 잠금 시험을 합니다. `--s9-lock-timeout 초`로 잠금 시험 프로세스를 기다리는 시간을 정합니다. |
| S10 | `client-secret`(필수), `foreign-token`(선택이지만 없으면 `미확인`) | `POST /applications/{client_id}/token`을 이 앱의 토큰, 다른 앱의 토큰, 폐기된 토큰으로 보내 상태 코드를 기록합니다. |

```bash
export SPIKE_DIR="$HOME/.sunreeview-spike"; mkdir -p -m 700 "$SPIKE_DIR"   # 0700
export SPIKE_CONFIRM_TEMPORARY=yes SPIKE_REPO="OPS계정/sunreeview-spike" SPIKE_CLIENT_ID="<Client ID>"

# S7: 출력된 주소를 LEARNER 브라우저에서 열고 코드를 입력합니다.
uv run python -m scripts.spike_github s7 --run

# S10: client secret은 app.curlrc(계약 문서 1.3절, 0600)로만 넘깁니다.
gh auth token > "$SPIKE_DIR/s10-foreign.txt" && chmod 600 "$SPIKE_DIR/s10-foreign.txt"   # OPS 로그인의 다른 앱 토큰
uv run python -m scripts.spike_github s10 --run \
  --secret-file client-secret="$SPIKE_DIR/app.curlrc" \
  --secret-file foreign-token="$SPIKE_DIR/s10-foreign.txt"

# S9
uv run python -m scripts.spike_github s9 --run
```

동작 메모입니다.

- S9는 새 refresh 쌍을 응답을 받는 즉시 저장 파일에 씁니다(임시 파일에 쓰고 바꿔 끼움). 동시 요청이 둘 다 실패하면 그 계정은 S7부터 다시 해야 하며, 이때 잠금 시험은 하지 못하므로 판정은 `미확인`입니다.
- 잠금 시험은 두 프로세스가 같은 시각에 시작해 `<저장 파일>.lock`에 `flock`을 겁니다. 잠금 안에서 저장 파일의 refresh 토큰이 시작 때와 다르면 "이미 갱신됨"으로 보고 건너뜁니다. 각 프로세스는 마지막에 자기가 쓴 토큰으로 `GET /user`를 한 번씩 부릅니다. 계약 문서의 `mtime` 비교 대신 refresh 토큰의 지문(sha256 앞 12자, 증거에는 값 없이 일치 여부만)을 비교합니다. 파일 시각의 해상도에 기대지 않기 위해서입니다.
- S10은 폐기된 토큰으로 `old_tokens.json`(S9가 남긴 회전 전 쌍)의 access 토큰을 씁니다. 파일이 없으면(S10을 S9보다 먼저 돌린 경우) S10이 학습자 토큰을 한 번 회전해 그 파일을 만듭니다. 회전 뒤에도 옛 access 토큰이 유효하면 `DELETE /applications/{client_id}/token`으로 그 토큰만 폐기하고 다시 확인합니다. 현재 토큰과 같은 값은 절대 폐기하지 않습니다.
- 증거의 토큰은 접두사 4글자와 길이만 남습니다. 응답 본문(토큰이 들어 있음)은 증거에 넣지 않고 필요한 필드만 옮깁니다.

### S1, S2, K12 (설치 토큰 git push와 archive, `s_git.py`)

세 항목은 설치 토큰을 씁니다. 토큰은 사람이 넘기지 않고 도구가 App 개인 키(`$SPIKE_DIR/app-key.pem`, 0600)로 JWT를 만들어 직접 발급합니다. 그래서 `--client-id`, `--installation-id`, `--repo`가 필요하고(환경 변수 `SPIKE_CLIENT_ID`, `SPIKE_INSTALLATION_ID`, `SPIKE_REPO`도 됩니다), 필수 비밀값 이름은 없습니다. 임시 리포에는 계약 문서 1.4절대로 `main` 브랜치가 있어야 합니다(S2가 `main`의 sha를 씁니다). 순서는 S2, K12, S1을 권합니다(`all`의 순서와 같습니다).

| 항목 | 비밀값 이름 | 하는 일 |
|---|---|---|
| S1 | `ops-user-token`(선택) | 설치 토큰을 발급하고 `git ls-remote`로 push 전 ref를 기록합니다. 커밋 1개를 만들어 `git push origin +HEAD:refs/heads/spike-s1`을 합니다(변형 A, 판정). 틀린 토큰의 push가 `--s1-bad-auth-timeout`(기본 30초) 안에 인증 오류로 끝나는지 봅니다(변형 C, 판정). `ops-user-token`이 있으면 그 토큰으로 `spike-s1-user`를 push해 기록만 합니다(변형 B). push 뒤 `ls-remote`를 다시 떠서 `spike-s1*` 밖의 ref가 그대로인지 보고, 작업 저장소의 모든 파일과 `.git/config`에서 토큰(과 그 Basic 인코딩)을 찾습니다. |
| S2 | 없음 | `contents: read` 설치 토큰으로 `GET /repos/<REPO>/commits/main`의 sha를 얻고 `GET /repos/<REPO>/tarball/main`과 `/tarball/<sha>`를 받습니다. 리디렉션 뒤 200, tar 목록(압축을 풀지 않음), 최상위 이름 끝이 sha 앞 7자, `.git` 없음을 확인합니다. 음성 대조군은 토큰 없음, 다른 리포(`--s2-other-repo`, 기본 `<OPS>/sunreeview-spike-not-installed`), `issues: read`만 가진 설치 토큰이며 모두 404나 403이어야 합니다. |
| K12 | 없음 | 합성 덱을 `--k12-notes`(기본 `50,500,2000`)의 노트 수와 `--k12-media-mb`(기본 `5,25`, 빈 문자열이면 없음)의 난수 미디어 크기마다 만들어 `deck-k12-<크기>` 브랜치로 push하고, 브랜치마다 tarball을 `--k12-runs`번(기본 3) 받아 상태, 바이트, 시간, 리디렉션 횟수와 중앙값을 기록합니다. 마지막에 한 번 더 받으면서 `tracemalloc`으로 스트리밍 다운로드의 파이썬 메모리 최대치를 잽니다. |

```bash
export SPIKE_DIR="$HOME/.sunreeview-spike"; mkdir -p -m 700 "$SPIKE_DIR"   # 0700
export SPIKE_CONFIRM_TEMPORARY=yes SPIKE_REPO="OPS계정/sunreeview-spike"
export SPIKE_CLIENT_ID="<Client ID>" SPIKE_INSTALLATION_ID="<installation id>"
# App 개인 키는 $SPIKE_DIR/app-key.pem (0600)

uv run python -m scripts.spike_github s2 --run
uv run python -m scripts.spike_github k12 --run --k12-notes 50,500 --k12-media-mb 5,25
uv run python -m scripts.spike_github s1 --run

# 선택: 사용자 토큰(변형 B)을 환경 변수로 넘깁니다. 값은 명령행에 쓰지 않습니다.
uv run python -m scripts.spike_github s1 --run --secret-env ops-user-token=OPS_USER_TOKEN

# 선택: dulwich 경로. 없으면 증거에 "건너뜀"이라고 남습니다.
uv run --with 'dulwich~=1.2' python -m scripts.spike_github s1 --run
```

동작 메모입니다.

- git은 사용자와 시스템 설정 없이(`GIT_CONFIG_GLOBAL`을 비우고 `GIT_CONFIG_NOSYSTEM=1`) 돕니다. `insteadOf`나 credential helper, LFS 필터가 시험에 끼어들지 않게 하기 위해서입니다. 토큰은 `core.with_installation_token_env`가 만든 `GIT_CONFIG_COUNT` 환경 변수로만 넘어가고 URL, 인수, `.git/config`에는 쓰이지 않습니다. 로컬 가짜 서버에는 `NO_PROXY`를 줍니다.
- 이 도구가 쓰는 브랜치는 `spike-s1`, `spike-s1-user`, `spike-s1-bad`, `spike-s1-dulwich`, `deck-k12-*`뿐이고 `main`에는 push하지 않습니다(코드가 이름을 검사합니다). 같은 이름이 있으면 덮어씁니다(`+` refspec). 그래서 다시 돌려도 됩니다.
- S1의 계약상 질문은 dulwich `~=1.2`가 토큰을 password로 받아 push하는가입니다. dulwich를 import할 수 있으면 push(변형 A)와 틀린 토큰 push(변형 C, 스레드에서 `--s1-bad-auth-timeout`까지만 기다려 멈춤 여부를 봅니다)를 모두 판정에 넣습니다. 건너뛰었거나 `--s1-dulwich off`이면 git 명령 경로가 모두 통과해도 결과 후보는 `미확인`이고 종료 코드는 1입니다. git 명령 경로의 단계는 증거에 그대로 남으므로 소유자가 읽고 정합니다. dulwich의 `porcelain.push` 인수 이름이 다르면 오류가 증거에 `불일치`로 남으니 그 메시지를 근거로 고칩니다.
- S2의 negative 대조군은 리디렉션을 따라가지 않습니다. 302가 오면 접근이 허용된 것이므로 `불일치`입니다. 설치 토큰에 `issues: read`를 줄 수 없는 App이면(발급이 422) 그 대조군은 `ok: null`로 기록하고 판정에서 빠집니다.
- K12의 메모리 값은 `tracemalloc`이 본 이 프로세스의 파이썬 할당 최대치입니다(소켓 버퍼와 커널 버퍼는 빠집니다). core의 스트리밍 다운로드는 64 KiB 청크로 읽어 파일에 쓰므로 archive 크기와 무관하게 작아야 하고, `buffered_download_estimate_bytes`(받은 바이트)와 비교해 둡니다. 큰 덱(수백 MB 이상)은 이 spike의 범위가 아니므로 증거 `notes`에 "Phase 4로 이월"이 들어갑니다. 받은 archive 파일은 측정 직후 지웁니다.
- 증거에는 토큰이 접두사 4글자와 길이로만 남고, git의 오류 출력은 끝 3줄만 가려서 남습니다.

### S11, K6 (commit, 병합, 요청 한도, `s_commit.py`)

두 항목은 설치 토큰을 씁니다. 토큰은 두 방법 중 하나로 받습니다. 기본은 도구가 App 개인 키(`$SPIKE_DIR/app-key.pem`, 0600)로 JWT를 만들어 직접 발급하는 것이고(`--client-id`, `--installation-id` 필요), 이미 발급한 토큰이 있으면 `--secret-env installation-token=ENVVAR`(또는 `--secret-file installation-token=PATH`)로 줍니다. 값은 명령행에 쓰지 않습니다. 발급한 토큰은 만료 5분 전에 다시 발급합니다. 임시 리포에는 계약 문서 1.4절대로 `main` 브랜치가 있어야 합니다. 두 항목 다 `--repo`가 필요하고, `all`에서는 S11이 K6보다 먼저 돕니다.

| 항목 | 하는 일 |
|---|---|
| S11 (가) | `GET git/ref/heads/main`과 `git clone` 뒤 `learner/spike-1`을 Git Data API(blob, tree, commit, ref)로 만들고 `git merge --no-ff`와 `git push origin main`으로 병합합니다. 이전 `main` 끝이 새 `main`의 조상이고 병합 commit의 부모가 2개인지 봅니다. 이어서 `learner/spike-2`로 거절 시험을 합니다. 두 번째 clone이 `main`을 먼저 push하면 원래 clone의 push가 거절되는지(거절 줄을 증거에 남김), `fetch`와 병합을 다시 하면 성공하는지, 두 이전 끝이 모두 새 `main`의 조상인지 봅니다. 커밋 작성자 이름은 API 응답의 `author.name`과 `committer.name`만 기록합니다(이메일은 기록하지 않습니다). |
| S11 (나) | `--s11-counts`(기본 `1,5,10,25,50`)의 N마다 `learner/spike-batch-<i>` 브랜치 N개에 commit을 만들고 `git push --force origin <브랜치들>` 한 번으로 올립니다. 요청(API 호출과 네트워크 git 명령) 사이에 `--s11-interval`초(기본 1, 1보다 작게 주면 1로 올림)를 둡니다. 처음 403/429나 git push 실패에서 즉시 멈추고 그 N을 `first_rate_limit_n`에 기록합니다. `Retry-After`만큼 기다리지 않습니다. |
| K6 | `--allow-rate-limit-probe`가 있어야 합니다. 먼저 `git push` 1회가 몇 건으로 세어지는지(브랜치 `--k6-push-counts` 개수별로 앞뒤 `GET /rate_limit`의 `used` 차이)를 재고, 이어서 blob, tree, commit, ref 갱신, merge, 읽기(대조군)를 종류별로 같은 간격(`--k6-interval`, 기본 1초)으로 처음 403/429까지 보냅니다. 마지막에 blob과 commit을 번갈아 섞어 보냅니다(`--k6-mixed-total`). |

항목 전용 옵션입니다.

| 옵션 | 기본값 | 뜻 |
|---|---|---|
| `--s11-counts 1,5,10` | `1,5,10,25,50` | (나)의 학습자 수. 빈 문자열이면 (나)를 건너뜁니다(그러면 판정은 `미확인`). |
| `--s11-interval 초` | 1 | 요청 사이 최소 간격. 1보다 작으면 1로 올립니다. |
| `--s11-repeats n` | 1 | N마다 새 commit으로 배치 push를 반복하는 횟수. |
| `--s11-max-requests n` | 400 | 요청 수 상한(API 호출과 네트워크 git 명령). |
| `--s11-wait-after-limit` | 끔 | 한도에 닿으면 한 번만 기다린 뒤 한 번 다시 시도합니다. 기다리는 시간은 `Retry-After`(git push는 알 수 없으므로 60초)와 `--s11-wait-max`(기본 120초) 중 작은 값입니다. |
| `--k6-kinds blob,tree,...` | 전부 | 시험할 종류(`blob,tree,commit,ref,merge,read`). |
| `--k6-max-per-kind n` | 120 | 종류별 최대 요청 수. |
| `--k6-max-requests n` | 900 | 준비, 복구 확인, 네트워크 git 명령까지 합친 요청 수 상한. |
| `--k6-interval 초` | 1 | 모든 종류에 같은 간격(최소 0.1). |
| `--k6-stop-after-rejections n` | 3 | 연속으로 n회 거부되면 남은 종류를 `측정 안 함`으로 두고 멈춥니다. |
| `--k6-recovery-wait 초` | 300 | 한도에 닿은 뒤 `Retry-After` 만큼 기다리고 `--k6-poll-interval`(기본 15초)마다 blob 하나를 `POST`해서(내용 생성 요청이 다시 받아들여지는 때를 보려는 것입니다. 읽기 요청은 한도 중에도 통과하므로 쓰지 않습니다) 복구 시간을 기록합니다. 이 시간 안에 복구하지 못하면 멈춥니다. 0이면 기다리지 않고 다음 종류로 넘어갑니다. |
| `--k6-push-counts 1,50` | `1,50` | git push 측정의 브랜치 수. 빈 문자열이면 건너뜁니다. |
| `--k6-mixed-total n` | 120 | 섞어 보내기 요청 수. 0이면 건너뜁니다. |

```bash
export SPIKE_DIR="$HOME/.sunreeview-spike"; mkdir -p -m 700 "$SPIKE_DIR"   # 0700
export SPIKE_CONFIRM_TEMPORARY=yes SPIKE_REPO="OPS계정/sunreeview-spike"
export SPIKE_CLIENT_ID="<Client ID>" SPIKE_INSTALLATION_ID="<installation id>"
# App 개인 키는 $SPIKE_DIR/app-key.pem (0600)

uv run python -m scripts.spike_github s11 --run
uv run python -m scripts.spike_github s11 --run --s11-counts 1,5,10 --s11-repeats 3

# K6은 마지막에, 한도를 일부러 건드립니다. 먼저 계획만 봅니다.
uv run python -m scripts.spike_github k6
uv run python -m scripts.spike_github k6 --run --allow-rate-limit-probe

# 이미 발급한 설치 토큰을 쓰려면 환경 변수 이름만 줍니다.
uv run python -m scripts.spike_github s11 --run --secret-env installation-token=INSTALL_TOKEN
```

동작 메모입니다.

- 판정 단계는 계약이 기대한 것을 확인하는 단계뿐입니다. 토큰 발급, `GET /rate_limit`, clone, fetch, 준비 요청은 `ok: null`로 기록만 합니다. 준비나 설정이 실패하면 그 단계에서 멈추고 증거 `notes`에 이유가 남으며 판정은 `미확인`입니다.
- S11은 끝까지 가지 못했거나 (나)를 건너뛰면 다른 단계가 모두 맞아도 `확인`을 제안하지 않습니다. 한도에 닿은 단계는 `ok: false`이므로 `불일치(대안 기록)`를 제안합니다(계약의 기대는 "닿지 않는다"입니다). `--s11-wait-after-limit`으로 복구해 끝까지 갔어도 닿은 기록은 남아 같은 제안이 나옵니다.
- git push는 응답 헤더를 보여 주지 않으므로 push가 한도에 닿으면 `Retry-After`를 알 수 없습니다. 증거의 `reason`은 본문에 rate limit이 보이면 `rate_limit`, 맨 403이나 429이면 `rate_limit_probable`입니다. 이때 바로 `GET /rate_limit`을 불러 `resources.core`와, 그 응답에 헤더가 있으면 `retry-after`를 함께 남깁니다.
- 계약 문서 (나) 표의 "flush 간격마다 5분씩" 반복은 하지 않습니다. 짧은 반복은 `--s11-repeats`와 `--s11-interval`로 합니다. (나)의 브랜치 이름은 (가)의 증거를 지우지 않도록 `learner/spike-batch-<i>`로 했습니다(계약 문서의 `learner/spike-$i`와 다릅니다).
- K6은 한 종류가 처음 막히는 순간을 기록하고 그 종류를 멈춥니다. 증거의 `accepted_content_requests_last_60s`와 `..._last_3600s`는 막히기 직전 60초와 3600초 동안 통과한 content-generating 요청(POST와 PATCH) 수이고, `retry_after_s`와 함께 분당/시간당을 가려내는 근거입니다. `window_guess`는 `Retry-After`가 120초 이하면 `minute`, 그보다 크면 `hour`로 짐작한 힌트일 뿐입니다. 앞 종류가 쓴 요청 수가 뒤 종류의 한도에 섞이므로, 종류 사이에 복구를 기다린 기록(`recovered_after_s`)과 함께 읽습니다.
- K6의 `ok`는 content-generating 종류가 한도에 닿았으면 `true`(계약의 가정과 같음), 상한까지 통과했으면 `null`(세지 않는다는 증거가 아니라 닿지 못한 것)입니다. 읽기 대조군은 한도에 닿으면 `false`입니다. 다섯 종류가 모두 `true`이고 `false`가 없으면 `확인`, 하나라도 `false`면 `불일치(대안 기록)`, 그 밖은 `미확인`입니다. merge가 204(병합할 것 없음)이면 센 것으로 보지 않고 `nothing_to_merge_204`에 따로 셉니다.
- merge 시험은 `k6-head-<i>` 브랜치를 한 번의 배치 push로 만들어 두고, `k6-base`에 하나씩 병합합니다. 준비에 쓴 요청(blob, commit, ref)은 요청 수 상한과 `accepted_content_requests_*` 집계에 들어갑니다. 임시 리포에 `k6-spike`, `k6-base`, `k6-head-*`, `k6-push-*` 브랜치가 남으며 같은 이름이 있으면 덮어씁니다.
- 증거에는 토큰이 접두사 4글자와 길이로만 남고 `Authorization` 헤더와 `retry-after`, `x-ratelimit-*` 외의 응답 헤더는 남기지 않습니다.

## report (증거를 계약 문서에 옮기기)

`report`는 `$SPIKE_DIR/evidence/*.json`을 읽기만 합니다. 네트워크도 비밀값도 쓰지 않으므로 `--secret-env`나 `--secret-file`이 없습니다.

```bash
uv run python -m scripts.spike_github report                      # 미리 보기만
uv run python -m scripts.spike_github report --write              # docs/spike/github-contract.md에 씁니다
uv run python -m scripts.spike_github report --evidence-dir "$SPIKE_DIR/evidence" --write /다른/사본.md
```

- 옵션 없이 부르면 항목마다 결과 후보와 한 문단 요약을 출력하고 파일은 바꾸지 않습니다.
- `--write`는 `- 증거:` 칸과 새 `- 결과(제안):` 줄만 씁니다. `- 결과:`와 `- 대안:`은 건드리지 않습니다.
- `- 결과(제안):` 줄은 `check_spike_report.py`가 읽지 않는 이름입니다. 소유자가 `- 결과:`를 직접 적어야 검사를 통과합니다.
- 소유자가 직접 쓴 `- 증거:` 칸은 건너뜁니다. 도구가 쓴 칸은 `[spike 도구 제안]`으로 시작하므로 다시 돌리면 갱신됩니다.
- 쓰기 전에 원본을 `$SPIKE_DIR`에 `.bak`(0600)으로 복사합니다. 증거나 요약에 토큰, JWT, 개인 키 모양이 있으면 아무것도 쓰지 않고 종료 코드 3으로 끝납니다.
- 결과 후보는 증거의 제안을 따르되, 판정 단계가 하나라도 실패했거나 판정 단계가 없으면 `확인`을 `불일치(대안 기록)`나 `미확인`으로 낮춥니다.

## 가짜 서버와 통합 시험

실제 GitHub에는 요청을 보내지 않고 `scripts/spike_github/fake_github.py`의 가짜 서버로 도구 전체를 시험합니다. 서버는 `127.0.0.1`의 임의 포트에서 돕니다.

- 가짜 서버는 device flow, `GET /user`, refresh 회전, `/applications/{client_id}/token`을 흉내 냅니다. App JWT와 설치 토큰, tarball과 리디렉션, Git Data API, 병합, `/rate_limit`, secondary 한도도 흉내 냅니다.
- git smart HTTP도 흉내 냅니다. `info/refs`, `git-upload-pack`, `git-receive-pack` 요청을 인증한 뒤 `git http-backend`가 임시 bare 저장소에서 답합니다(`fake_git.py`). push 결과는 서버 안의 저장소로 되읽어 REST 응답과 tarball에도 보입니다.
- 한도 시험을 위해 `configure_secondary(lockout_seconds=...)`를 둡니다. 한 번 거절되면 그 시간 동안 계속 거절하고 끝나면 세기를 0부터 다시 합니다. 기본은 꺼져 있고 미끄러지는 창입니다.
- `tests/spike_github/test_integration.py`는 `__main__.main`을 `--run --api-base http://127.0.0.1:<포트>`로 불러 8개 항목을 끝까지 돌립니다. 환경 변수와 `SPIKE_DIR`(0700)은 시험 안에서 `tmp_path` 아래에 만듭니다. 키는 `openssl`이 만들고 토큰은 모두 가짜 서버가 만듭니다.
- 이 시험은 device flow 승인을 가짜 서버가 바로 해 주도록 `set_auto_approve`를 씁니다. 시계는 가짜 서버의 수동 시계이므로 기다림에 실제 시간이 들지 않습니다.
- 시험이 확인하는 것은 다음과 같습니다. `all`이 계약 1.6절 순서로 7개를 돌리고 K6은 플래그가 있어도 건너뜁니다. `status` 표가 증거와 맞습니다. 안전 가드가 모든 항목과 모든 거부 조건에서 요청 전에 막습니다. 증거와 출력에 토큰과 키가 없습니다. 500, 만료 토큰, 느린 응답, 연결 끊김에서도 도구가 끝나고 증거에 `불일치(대안 기록)`나 `미확인`이 남습니다.
- 시험 전체는 `conftest.py`의 상시 가드 아래에서 돕니다. 127.0.0.1이 아닌 곳으로 이름을 찾거나 연결하려 하면 그 시험이 바로 실패합니다.
- 모든 git 호출(`ctx.git`과 `core.run_git`)은 소유자의 전역과 시스템 git 설정, 프록시, `core.hooksPath`를 쓰지 않는 환경(`core.sanitized_git_env`)에서 돕니다. 설치 토큰이 `http.extraHeader`로 가기 때문입니다.
- `--api-base`와 다른 기준 URL은 쿼리, 조각, 사용자 정보, 공백이 없어야 합니다. `SPIKE_DIR`은 안쪽 심볼릭 링크가 밖을 가리키거나, 부모가 그룹이나 모두에게 쓰기 가능(sticky 없음)이거나, 프로젝트 저장소와 같은 git 저장소의 작업 트리 안이면 거부합니다. 증거 디렉터리가 심볼릭 링크이면 쓰지 않습니다.
- 항목 모듈은 가드를 두 번 부릅니다. CLI가 한 번, 각 `run_<항목>`이 처음에 한 번 더 부릅니다. 항목 모듈은 `socket`, `urllib.request` 등을 직접 import하지 않는다는 것도 시험합니다.
- 시험 전체는 `uv run pytest tests/spike_github -q`입니다. git 명령을 많이 부르므로 몇 분 걸립니다(추측입니다: 2분에서 4분).

## 문서와 다른 점, 확인하지 못한 것

통합 단계에서 계약 문서와 어긋난 곳을 찾아 고친 내용과, 실제 서버에서만 알 수 있는 것을 적습니다.

- S11 (가)의 학습자 브랜치 커밋은 서버 clone과 `git commit`이 아니라 REST Git Data API(blob, tree, commit, ref)로 만듭니다. 그래서 (가)는 "설치 토큰으로 `learner/<id>`를 git push한다"를 확인하지 않습니다. 그것은 (나)가 확인합니다. (가)는 K6 전에 내용 생성 요청 몇 건을 씁니다.
- S11의 실패 단계에는 시각(`at`)과 git 오류 전체(`error_message`, 1500자까지)가 남습니다. `Retry-After`는 git이 알려 주지 않아 알 수 없습니다.
- K12의 기본 media 크기는 5MB와 25MB입니다. 계약 문서 표의 100MB 행은 `--k12-media-mb 5,25,100`으로 줍니다. GitHub의 파일 100MB 제한에 걸릴 수 있어 기본에서 뺐습니다.
- K6의 복구 시간은 한도에 닿은 종류의 요청과 같은 내용 생성 요청(blob 하나)을 `--k6-poll-interval`마다 보내 처음 받아들여진 때까지로 잽니다. 읽기 요청은 한도 중에도 통과하므로 쓰지 않습니다. 복구 확인용 blob도 요청 수에 들어갑니다.
- K6의 push 측정(`rate_limit_used_delta`)은 `GET /rate_limit`의 core 카운터만 봅니다. 내용 생성 카운터는 거기서 보이지 않으므로, 이 값이 0이어도 push가 내용 생성 요청으로 세어지지 않는다는 증거는 아닙니다. 증거의 `counter` 필드가 이 한계를 적습니다.
- K6은 한 종류가 막히면 멈춰서, 계약 11.3절의 "시간당 500건을 모든 종류가 나눠 쓴다"는 모델에서는 `확인`에 이르지 못할 수 있습니다. 증거의 `accepted_last_3600s_minus_contract_500`이 막힌 시점의 통과 수와 500의 차이이고, 기본 속도(초당 1건)는 분당 80건에 닿지 못하므로 분당 한도는 `--k6-interval`을 줄여야 봅니다.
- K6에서 학습자 사용자 토큰으로 같은 호출을 해 한도가 설치 토큰별인지 App별인지 가리는 관찰은 하지 않습니다. 소유자가 설치 토큰을 바꿔 K6을 두 번 돌려 비교합니다.
- S10은 회전 뒤에도 옛 access 토큰이 유효하면 `DELETE /applications/{client_id}/token`으로 폐기합니다. 이 호출은 계약 문서에 없는 가정입니다. 같은 grant를 같이 끝내면 뒤의 S9가 실패할 수 있으니 그 경우 증거의 단계 순서를 보고 판단합니다.
- S9에서 동시 refresh가 둘 다 성공하면 늦게 끝난 쪽의 쌍을 최신으로 저장합니다. 어느 쪽이 유효한지가 S9의 질문이므로 이것은 가정입니다. 잠금 시험이 실패하면 이 가정부터 의심합니다.
- S7 증거에는 학습자 login을 남기지 않고 `login_matches_learner_login`만 남깁니다.

- S2의 음성 대조군 (다)는 계약 문서가 `issues: read`만 가진 설치 토큰을 요구합니다. 계약 1.3절의 App에는 Issues 권한이 없어 실제 GitHub는 발급을 422로 거절할 가능성이 큽니다. 그래서 도구는 먼저 `issues: read`를 시도하고 거절되면 `metadata: read`만 가진 토큰으로 바꿉니다. 둘 다 거절되면 그 대조군은 `ok: null`로 남고 판정에서 빠집니다.
- S10은 `access_token`을 JSON 본문으로 보냅니다. 계약 문서의 curl 예시는 form 본문(`--data-urlencode`)입니다. GitHub REST 문서가 JSON이라 그쪽을 골랐습니다. 실제 서버가 JSON을 거절하면 `s_user.py`의 `check` 함수를 `form=`으로 바꾸고 이 절을 고칩니다.
- S9의 잠금 시험은 계약 문서의 파일 `mtime` 비교 대신 refresh 토큰 지문을 비교합니다. 파일 시각의 해상도에 기대지 않기 위해서입니다.
- S11 (나)는 브랜치 이름이 `learner/spike-batch-<i>`입니다. 계약 문서의 `learner/spike-$i`는 (가)의 증거를 덮어씁니다. flush 간격마다 5분씩 도는 시험도 자동화하지 않았습니다.
- K6의 merge 시험은 머리 브랜치 `k6-head-<i>`를 배치 push 한 번으로 만들어 둡니다. 계약 문서는 API commit을 반복합니다. 요청 수를 아끼기 위한 차이입니다.
- K6의 git push 측정이 한도에 걸리면 K6 전체가 멈춥니다. S11 직후에 돌리지 말고 한 시간쯤 쉬었다가 돌립니다. 통합 시험도 K6 앞에서 가짜 시계를 한 시간 앞으로 보냅니다.
- 실제 GitHub의 응답 모양은 한 번도 보지 못했습니다. device flow, refresh, `/applications/{client_id}/token`, secondary 한도, `Retry-After`는 계약 문서와 공개 문서를 따른 가정입니다. 실제 응답이 다르면 증거 JSON의 `observed`를 근거로 도구와 계약 문서를 고칩니다.
- git은 응답 헤더를 보여 주지 않습니다. push가 한도에 닿아도 `Retry-After`는 알 수 없고, 도구는 바로 `GET /rate_limit`을 불러 남은 단서를 적습니다.
- 가짜 서버의 tarball 리디렉션은 `localhost`로 갑니다. 실제는 `codeload.github.com`입니다. 호스트가 바뀌면 인증 헤더를 빼는 동작은 두 경우 모두 같은 코드입니다.
- dulwich 경로는 이 환경에 dulwich가 없어 실제 서버로 실행해 보지 못했습니다. `porcelain.push`의 인수 이름은 첫 실행에서 어긋날 수 있습니다.
