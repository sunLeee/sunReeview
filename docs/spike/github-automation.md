# GitHub 계약 spike 자동화 도구 (프로필 P: fork와 PR)

이 문서는 `docs/spike/github-contract-p.md`의 항목 중 S8, K1, K2, K3을 명령 몇 개로 돌리는 Python 도구의 사용법과 내부 계약입니다. 서버(릴레이)가 없는 fork와 PR 방식용입니다. 도구는 `scripts/spike_github/`에 있고 시험은 `tests/spike_github/`에 있습니다. 표준 라이브러리만 씁니다. 검증기 파일을 만들 때만 저장소의 `sunreeview` 패키지를 부릅니다.

옛 서버 방식(프로필 R) 항목 S1, S2, S7, S9, S10, S11, K6, K12는 **legacy**입니다. 코드는 남아 있고 이름으로 부르면 돌지만 `all`에는 들어가지 않습니다. 그 사용법은 이 문서에서 뺐습니다(커밋 `6be1ccf`의 이 문서에 있습니다). 이 문서의 S1과 S12는 도구 항목이 아닙니다. 소유자가 손으로 합니다.

## 1. 목적

- 같은 요청을 같은 순서로 보내고, 관찰한 값을 증거 JSON으로 남깁니다.
- 증거 JSON은 판정을 제안할 뿐입니다. `github-contract-p.md`의 `- 결과:` 줄은 소유자가 증거를 읽고 직접 적습니다.
- 도구는 임시 계정 2개(`OPS`, `LEARNER`)와 공개 시험 저장소와 OAuth App이 준비된 뒤에 소유자가 돌립니다. 준비 절차는 `github-account-checklist.md`입니다.
- 이 도구를 만든 쪽은 실제 GitHub 서버에 요청을 보내지 않았습니다. 시험과 실행 확인은 `127.0.0.1`의 가짜 서버로만 했습니다. 실제 응답 형식이 다르면 증거 JSON의 `observed`를 기준으로 고칩니다.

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
| 비밀값 파일 | `--secret-file`과 `SPIKE_OPS_TOKEN_FILE`, `SPIKE_LEARNER_TOKEN_FILE`은 절대 경로, 저장소 밖, 권한 0600 | 거부 |
| 요청 한도 탐색(legacy K6) | `--allow-rate-limit-probe` | K6만 거부. 새 항목은 한도를 건드리지 않음 |

토큰 취급 규칙입니다.

- 토큰, 개인 키, client secret은 명령행 인수로 받지 않습니다. `--token`, `--password`, `--client-secret`처럼 비밀값 이름이 들어간 옵션은 만들지 않았고, 쓰면 값을 출력하지 않고 거부합니다. 토큰이나 JWT, 개인 키 모양의 인수도 거부합니다.
- 비밀값은 `--secret-env 이름=환경변수이름` 또는 `--secret-file 이름=0600파일경로`로만 넘깁니다. 이름은 `ops-token`과 `learner-token`입니다. 파일 경로는 환경 변수 `SPIKE_OPS_TOKEN_FILE`과 `SPIKE_LEARNER_TOKEN_FILE`로도 줍니다. 도구는 값을 메모리에만 두고, 읽는 즉시 "가려야 할 값"으로 등록합니다.
- 로그, 증거 JSON, 오류 메시지에서 토큰은 접두사 4글자와 길이(`xxxx***(len=40)`)로만 남깁니다. 12자보다 짧은 값은 길이만 남깁니다. `Authorization` 헤더와 `curl -v` 식 출력은 남기지 않습니다.
- 증거를 파일로 쓰기 직전에 가리기를 강제하고, 쓸 글자에 등록된 비밀값이나 토큰, JWT, 개인 키 모양이 남아 있으면 쓰지 않고 멈춥니다.
- git에는 토큰을 URL이나 `.git/config`에 넣지 않고 호출 1회의 환경 변수(`GIT_CONFIG_COUNT` 방식, 계약 문서 1.4절과 같음)로만 줍니다.
- HTTP 요청에는 재시도가 없고 타임아웃이 반드시 있습니다(기본 30초, `--timeout`). 리디렉션은 기본으로 따라가지 않습니다. 따라갈 때는 호스트가 바뀌면 인증 헤더를 빼고, 가짜 서버 클라이언트는 로컬이 아닌 주소로 가지 않습니다.

## 3. 사용법

항상 dry-run으로 먼저 봅니다. dry-run은 요청도 파일 쓰기도 하지 않고, 항목별 계획과 `--run`이 아직 거부할 조건을 출력합니다.

```bash
# 저장소 루트에서. 준비 절차는 github-account-checklist.md의 6단계입니다.
export SPIKE_DIR="$HOME/.sunreeview-spike"
export SPIKE_OPS_TOKEN_FILE="$SPIKE_DIR/ops-token"      # 0600 파일 경로. 값이 아닙니다.
export SPIKE_REPO="OPS계정/sunreeview-spike"
export SPIKE_CLIENT_ID="<OAuth App의 Client ID>"

uv run python -m scripts.spike_github all           # 계획만(기본이 dry-run입니다)
uv run python -m scripts.spike_github setup-check   # 준비 점검 계획만. 요청을 보내지 않습니다.
```

실제로 돌리려면 확인 변수를 갖추고 `--run`을 줍니다.

```bash
export SPIKE_CONFIRM_TEMPORARY=yes
uv run python -m scripts.spike_github setup-check --run --ops-login OPS계정 --learner-login 개인계정
uv run python -m scripts.spike_github all --run --ops-login OPS계정 --learner-login 개인계정
uv run python -m scripts.spike_github status
```

`<항목>`은 `s8`, `k2`, `k1`, `k3`, `all`, `status`, `setup-check`, `report` 중 하나입니다. legacy 항목 `s1`, `s2`, `s7`, `s9`, `s10`, `s11`, `k6`, `k12`도 이름으로 부를 수 있습니다.

| 항목 | 동작 |
|---|---|
| `all` | S8, K2, K1, K3의 순서로 실행합니다. S8이 fork와 LEARNER 토큰을 만들고, K2가 ruleset을 켜고, K1이 그 ruleset 아래에서 검증기 workflow를 돌리고, K3이 workflow 실행 기록을 읽습니다. 한 항목이 오류로 멈춰도 나머지는 계속하고 오류는 그 항목의 증거에 `미확인`으로 남깁니다. |
| `status` | `$SPIKE_DIR/evidence/`를 읽어 S8, K1, K2, K3의 상태(증거 유무, 제안 판정, 성공한 판정 단계 수, 끝난 시각)를 표로 보여 줍니다. 파일을 쓰지 않습니다. |
| `setup-check` | 준비가 됐는지 읽기 요청으로 점검하고 빠진 것을 한국어로 알려 줍니다. dry-run은 요청을 보내지 않습니다. `--run`은 안전 가드를 통과한 경우에만 요청합니다. 쓰지 않습니다. |
| `report` | 증거 JSON을 읽어 `github-contract-p.md`에 옮길 제안을 미리 보여 주거나(`--write` 없음) 문서에 적습니다. 네트워크가 필요 없습니다. `--legacy`는 옛 R 항목과 `github-contract.md`용입니다. 아래 `report` 절을 봅니다. |

공통 옵션입니다.

| 옵션 | 뜻 |
|---|---|
| `--dry-run` / `--run` | 계획만(기본) / 실제 실행. 둘 중 하나만 줍니다. |
| `--api-base URL` | 기본 `https://api.github.com`. 가짜 서버 시험에는 `http://127.0.0.1:포트`. |
| `--web-base URL`, `--git-base URL` | device flow 주소, git 원격 주소. `--api-base`가 로컬이면 같은 주소가 기본입니다. |
| `--repo 소유자/이름` | 운영자의 공개 임시 저장소. 환경 변수 `SPIKE_REPO`로도 줍니다. |
| `--client-id` | OAuth App의 Client ID(비밀이 아닙니다). `SPIKE_CLIENT_ID`로도 줍니다. device flow에는 이것만 씁니다(client secret 없음). |
| `--ops-login`, `--learner-login` | 계정 이름. 주면 토큰의 주인과 맞는지 확인합니다. |
| `--secret-env 이름=ENVVAR`, `--secret-file 이름=PATH` | 비밀값의 출처. 이름은 `ops-token`(필수)과 `learner-token`(선택)입니다. `learner-token`을 주면 S8이 device flow를 건너뜁니다. |
| `--s8-max-wait 초` | S8이 브라우저 승인을 기다리는 최대 시간. |
| `--k1-max-wait 초` | K1이 dispatch한 workflow 실행을 기다리는 최대 시간(기본 600). |
| `--timeout 초` | HTTP 타임아웃. 기본 30. |

종료 코드입니다.

| 코드 | 뜻 |
|---|---|
| 0 | 실행한 항목이 모두 `확인`을 제안했습니다(dry-run, `status`, 빠진 것이 없는 `setup-check`도 0). |
| 1 | 끝났지만 `확인`이 아닌 제안이 있습니다. `setup-check`에서는 빠진 것이 있습니다. K3은 `schedule` 실행이 아직 없으면 `미확인`입니다. |
| 2 | 명령행 형식 오류(argparse). |
| 3 | 안전 가드나 설정 검사가 거부했습니다. 아무것도 보내지 않았습니다. |
| 4 | 항목 모듈을 불러오지 못했거나 실행 중 오류가 났습니다. |

시험은 `uv run pytest tests/spike_github -q`로 돕니다.

### 항목이 보내는 요청

| 항목 | 누가 | 요청과 기대 |
|---|---|---|
| S8 (가) | LEARNER | `POST {web}/login/device/code`(client_id, scope=`public_repo`). 코드와 주소를 출력하고 폴링합니다. 토큰의 scope는 `public_repo`뿐이어야 하고 refresh token은 없어야 합니다. `GET /user`의 id. |
| S8 (나) | LEARNER | `POST /repos/{o}/{r}/forks`(`default_branch_only`), fork가 읽힐 때까지 `GET`. 한 번 더 `POST`해 기존 fork의 응답을 봅니다. |
| S8 (다) | LEARNER | blob, tree(`base_tree`), commit을 만들고 `PATCH git/refs/heads/learner/<id>`를 `force=false`로 보냅니다. 갈라진 commit의 갱신은 422(또는 409)로 거절되어야 합니다. |
| S8 (라) | LEARNER | `POST /pulls`(head `login:branch`, base `main`)로 PR을 열고, commit을 더 올리면 PR의 head가 따라가는지 봅니다. |
| S8 (마) | OPS | `PUT /pulls/{n}/merge`(`merge_method=merge`, `sha` 고정)로 병합하고 PR이 닫히는지 봅니다. |
| S8 (바) | LEARNER | 병합 뒤 같은 브랜치에서 새 PR을 열어 봅니다(VA-C35). `POST merge-upstream`의 응답을 기록합니다. 브랜치를 `main` tip으로 되돌린 뒤(먼저 `force=false`, 안 되면 fork에서만 `force=true`) 새 PR이 열리는지 봅니다. |
| K2 | OPS | `POST /rulesets`(`deletion`, `non_fast_forward`)를 켜고, `main` force-push와 삭제가 거절되는지, 병합은 통과하는지 봅니다. |
| K1 (가) | OPS | 옛 `sha`로 병합하면 409, 새 `sha`로 병합하면 200. 동기 응답 시간을 기록합니다(`merge-async` 판단용). |
| K1 (나) | OPS | `PUT /contents/...`로 init-records-repo의 파일을 올립니다. roster에 LEARNER를 더합니다. `POST /actions/workflows/validate-records.yml/dispatches` 뒤 실행이 끝나기를 기다립니다. 올바른 PR이 병합되고 잘못된 PR이 `rejected` 라벨과 `E_` 코멘트를 받는지 봅니다. |
| K3 | OPS | workflow 파일의 트리거, workflow state, `GET /actions/runs?event=schedule`의 간격, dispatch 지연을 읽습니다. |
| 모두 | 둘 다 | 응답마다 `x-ratelimit-*` 헤더를 증거에 남기고 `GET /rate_limit`를 읽습니다. 한도를 건드리지 않습니다. |

토큰의 범위 헤더(`x-oauth-scopes`)도 증거에 남습니다. `public_repo`로 fork가 안 되면 S8의 fork 단계가 4xx로 기록되고 항목은 `미확인`이나 `불일치(대안 기록)`입니다.

## 4. 모듈 계약

항목 이름과 모듈의 대응은 `core.ITEM_MODULES`에 있습니다.

| 항목 | 모듈 |
|---|---|
| s8, k2, k1, k3 | `scripts/spike_github/s_pr.py` (프로필 P, 현재) |
| s1, s2, k12 | `scripts/spike_github/s_git.py` (legacy) |
| s7, s9, s10 | `scripts/spike_github/s_user.py` (legacy) |
| s11, k6 | `scripts/spike_github/s_commit.py` (legacy) |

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
  "item": "S8",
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

1. `status`로 4개 항목(S8, K1, K2, K3)이 모두 기록됐는지 봅니다.
2. `report`(옵션 없이)로 항목별 제안과 요약을 미리 봅니다. 아래 "report" 절을 봅니다.
3. 각 JSON의 `steps`와 `notes`를 읽고 `github-contract-p.md`의 해당 항목에 `- 결과:`, `- 증거:`, 불일치면 `- 대안:`을 소유자가 직접 적습니다. `report --write`는 `- 증거:`와 `- 결과(제안):`만 채우고 `- 결과:`는 건드리지 않습니다. 증거 칸에는 JSON 전체를 붙이지 않고 필요한 값만 옮깁니다.
4. 커밋 전에 `uv run python scripts/check_spike_report.py docs/spike/github-contract-p.md`를 돌립니다.
5. 시험이 끝나면 `github-account-checklist.md`의 8단계대로 저장소, fork, OAuth App, `$SPIKE_DIR`을 지웁니다. 증거 JSON도 `$SPIKE_DIR`에 있으므로 함께 지워지니, 필요한 값은 그 전에 옮깁니다.

## report (증거를 계약 문서에 옮기기)

`report`는 `$SPIKE_DIR/evidence/*.json`을 읽기만 합니다. 대상은 S8, K1, K2, K3입니다. S1과 S12 칸은 건드리지 않습니다. 네트워크도 비밀값도 쓰지 않으므로 `--secret-env`나 `--secret-file`이 없습니다.

```bash
uv run python -m scripts.spike_github report                      # 미리 보기만
uv run python -m scripts.spike_github report --write              # docs/spike/github-contract-p.md에 씁니다
uv run python -m scripts.spike_github report --evidence-dir "$SPIKE_DIR/evidence" --write /다른/사본.md
```

- 옵션 없이 부르면 항목마다 결과 후보와 한 문단 요약을 출력하고 파일은 바꾸지 않습니다.
- `--write`는 `- 증거:` 칸과 새 `- 결과(제안):` 줄만 씁니다. `- 결과:`와 `- 대안:`은 건드리지 않습니다.
- `- 결과(제안):` 줄은 `check_spike_report.py`가 읽지 않는 이름입니다. 소유자가 `- 결과:`를 직접 적어야 검사를 통과합니다.
- 소유자가 직접 쓴 `- 증거:` 칸은 건너뜁니다. 도구가 쓴 칸은 `[spike 도구 제안]`으로 시작하므로 다시 돌리면 갱신됩니다.
- 쓰기 전에 원본을 `$SPIKE_DIR`에 `.bak`(0600)으로 복사합니다. 증거나 요약에 토큰, JWT, 개인 키 모양이 있으면 아무것도 쓰지 않고 종료 코드 3으로 끝납니다.
- 결과 후보는 증거의 제안을 따르되, 판정 단계가 하나라도 실패했거나 판정 단계가 없으면 `확인`을 `불일치(대안 기록)`나 `미확인`으로 낮춥니다.

## 가짜 서버와 통합 시험

실제 GitHub에는 요청을 보내지 않고 `tests/scenarios/_fake_github.py`의 가짜 서버로 새 항목 전체를 시험합니다. 서버는 `127.0.0.1`의 임의 포트에서 돕니다.

- 이 가짜 서버는 fork, Git Data API, PR, 병합, 라벨, 코멘트를 이미 압니다. 이번에 `GET /rate_limit`, `PUT contents`, `DELETE git/refs`, ruleset, workflow 목록과 `workflow_dispatch`와 실행 기록, OAuth App형 device flow(`gho_` 토큰, scope, refresh 없음)를 더했습니다.
- `workflow_dispatch`는 시험이 준 함수를 스레드로 돌립니다. 통합 시험은 거기서 실제 검증기(`sunreeview.validator`)를 가짜 서버에 대해 한 번 돌립니다. 그래서 병합, 라벨, 코멘트가 진짜 검증기의 결정입니다.
- `tests/spike_github/test_pr_items.py`에 시나리오가 둘 있습니다. 하나는 `all --run`을 끝까지 돌리고 `setup-check`, `report --write`, 검사기까지 잇습니다. 다른 하나는 가드를 어긴 설정에서 모든 새 항목 실행기와 `setup-check`가 요청 전에 거부되는지 봅니다.
- 기존 `tests/spike_github/test_core.py`는 가드, 증거 기록, 명령행, 가림을 시험합니다. 이 시험들은 그대로입니다.
- 가짜 서버가 흉내 내지 못하는 것: `schedule` 실행(K3은 `미확인`으로 끝남), 실제 응답 모양, 한도, `GITHUB_TOKEN` 권한 거절, workflow 파일을 올릴 때의 `workflow` 범위 검사.
- 시험 전체는 `conftest.py`의 상시 가드 아래에서 돕니다. 127.0.0.1이 아닌 곳으로 이름을 찾거나 연결하려 하면 그 시험이 바로 실패합니다.
- 모든 git 호출(`ctx.git`과 `core.run_git`)은 소유자의 전역과 시스템 git 설정을 쓰지 않는 환경에서 돕니다. 새 항목은 git을 부르지 않고 REST만 씁니다.
- `--api-base`와 다른 기준 URL은 쿼리, 조각, 사용자 정보, 공백이 없어야 합니다. `SPIKE_DIR`은 안쪽 심볼릭 링크가 밖을 가리키거나, 부모가 그룹이나 모두에게 쓰기 가능(sticky 없음)이거나, 프로젝트 저장소와 같은 git 저장소의 작업 트리 안이면 거부합니다.
- 항목 모듈은 가드를 두 번 부릅니다. CLI가 한 번, 각 `run_<항목>`과 `run_setup_check`가 처음에 한 번 더 부릅니다.

## 확인하지 못한 것

- 실제 GitHub의 응답 모양은 한 번도 보지 못했습니다. device flow의 `scope` 입력, fork 응답 코드, `merge-upstream`, ruleset API, workflow dispatch는 공개 문서를 따른 가정입니다. 실제 응답이 다르면 증거 JSON의 `observed`를 근거로 도구와 문서를 고칩니다.
- `gh auth token`이 내보낸 OAuth 토큰(범위 `repo`, `workflow`)으로 workflow 파일을 올릴 수 있는지는 K1이 확인합니다. 안 되면 K1은 올리기 단계에서 멈추고 증거에 상태 코드가 남습니다. 그때는 5단계의 웹 업로드로 올립니다.
- S8의 병합 뒤 새 PR(VA-C35)은 어느 쪽 결과가 나와도 오류가 아닙니다. 직접 열리면 그대로 기록하고, 안 열리면 복구 경로를 시험합니다. 복구 단계만 판정에 들어갑니다.
- 브랜치를 되돌리는 `force=true`는 LEARNER의 fork에만 보냅니다. 운영자 저장소에는 K2의 시험(거절되어야 하는 force-push) 외에 force 갱신이 없습니다.
- K1은 `spike-k1a`, `spike-k1b`, `spike-k1c`, K2는 `spike-k2` 브랜치를 fork에 만듭니다. 다시 돌리면 그 브랜치를 fork에서 `main` tip으로 되돌립니다.
- K1은 workflow 파일을 올린 직후 `workflow_dispatch`를 보냅니다. 실제 GitHub가 새 workflow를 인식하기까지 몇 초가 걸려 404를 줄 수 있다는 것은 가정이며 재시도하지 않습니다. 404면 1분 뒤 `k1 --run`을 다시 돌립니다(올리기 단계는 이미 있는 파일을 그대로 둡니다).
- OPS 토큰은 저장소 소유자 계정의 것이어야 합니다(`--ops-login`을 주면 그 이름과도 같아야 합니다). 이미 있는 LEARNER fork가 운영자 저장소의 fork가 아니면 S8, K1, K2는 쓰기 전에 멈춥니다.
- K3의 `schedule` 지연 관찰은 workflow가 올라간 뒤 시간이 지나야 의미가 있습니다. 7일 관찰, 60일 비활성화, `pull_request_target` 정책(VA-C33)은 도구가 보지 않습니다.
- 검증기 파일을 만들 때 `sunreeview` 패키지를 부르므로 `uv run`으로 돌립니다.
