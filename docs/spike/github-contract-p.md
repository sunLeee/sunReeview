<!-- spike-report: github-contract-p -->
# GitHub 계약 spike 보고서 (프로필 P) 틀

이 문서는 프로필 P(공개 운영자 리포와 학습자 fork의 PR)가 기대하는 GitHub 동작의 항목 정의와 기대 결과를 담습니다. 항목 목록은 이 문서가 정합니다.

- 항목은 처음에 모두 "미확인"이었습니다. 2026-12-17에 실제 GitHub에서 S8, K1, K2, K3을 실행해 결과를 적었습니다.
- S1과 S12는 수동 항목이라 "미확인"으로 남아 있습니다. 소유자가 직접 합니다.
- 실행 절차는 `github-automation.md`에, 계정 준비는 `github-account-checklist.md`에 있습니다. 이 문서 자체는 GitHub API를 호출하지 않습니다. 결과는 소유자가 실행한 도구의 관찰입니다.
- 기존 보고서 `github-contract.md`는 프로필 R용이며 고치지 않았습니다. R용 S2, S7, S9, S10, S11, K6, K12는 폐기합니다.
- 대상은 S1, S8, S12, K1, K2, K3입니다. S9는 OAuth 토큰에 refresh가 있을 때만 하므로 대상이 아닙니다. K5는 Phase 4에서 합니다.
- 근거 문서: `docs/design/data-contract.md` 11.5절과 18.2절, `docs/design/decisions.md`의 "전송 프로필 변경", `docs/spec/profile-p.md` 7.2절.
- 검사기 `scripts/check_spike_report.py`는 이 틀의 종류 `github-contract-p`와 항목 목록(S1, S8, S12, K1, K2, K3)을 압니다. 형식 규칙(제목 `### ID. ...`, 결과 줄 하나, 증거와 대안 줄)은 그대로입니다.

## 도구가 하는 항목

spike 도구(`python -m scripts.spike_github`)는 S8, K1, K2, K3을 돌립니다. S1과 S12는 앱 코드와 macOS 키체인에 관한 항목이라 소유자가 손으로 합니다.

| 도구 항목 | 이 문서의 항목 | 도구가 하는 확인 |
|---|---|---|
| `s8` | S8 | device flow 토큰(scope `public_repo`)과 `GET /user`, fork와 대기, Git Data API commit과 `force=false`(갈라진 갱신은 거절), PR 열기와 갱신, 병합, 병합 뒤 새 PR(VA-C35), 브랜치를 `main` tip으로 되돌리기, `merge-upstream` |
| `k1` | K1 | 옛 `sha`로 병합하면 409, 새 `sha`로 병합하면 200과 PR 닫힘. 검증기 파일을 Contents API로 올리고 `workflow_dispatch`를 실행해 `GITHUB_TOKEN`이 병합과 라벨과 코멘트를 하는지. 트리거가 `schedule`과 `workflow_dispatch`뿐인지 |
| `k2` | K2 | ruleset(force-push와 삭제 금지) 아래에서 `main` force-push와 삭제가 거절되는지, 병합은 통과하는지 |
| `k3` | K3 | workflow 상태, 트리거, 읽힌 `schedule` 실행의 간격과 `workflow_dispatch` 지연. 7일 관찰과 60일 규칙은 소유자가 합니다 |

요청 한도는 응답 헤더와 `GET /rate_limit`로 관찰만 합니다. 한도를 일부러 건드리는 항목은 없습니다.

## 결과 칸을 적는 법

항목마다 `- 결과:` 줄이 하나 있습니다. 값은 아래 셋 중 하나입니다. 글자를 그대로 씁니다.

| 값 | 뜻 |
|---|---|
| `확인` | 계약이 기대한 대로 동작했습니다. 증거 칸에 근거를 적습니다. |
| `불일치(대안 기록)` | 기대와 달랐습니다. 무엇이 달랐는지는 증거 칸에, 계약을 어떻게 바꿀지는 대안 칸에 적습니다. |
| `미확인` | 아직 시험하지 않았습니다. 처음 상태입니다. |

규칙은 다음과 같습니다.

1. `- 결과:` 줄은 항목마다 정확히 하나여야 합니다. 항목 제목은 지우거나 바꾸지 않습니다.
2. `불일치(대안 기록)`는 대안 칸이 비어 있지 않아야 합니다. `확인`과 `불일치`는 증거 칸이 비어 있지 않아야 합니다.
3. 토큰, 개인 키, JWT 같은 비밀값을 문서에 적지 않습니다.

## 항목

### S1. dulwich로 토큰 인증 단일 브랜치 HTTPS push

| 칸 | 내용 |
|---|---|
| 확인할 것 | 교사 게시에서 dulwich가 토큰을 password로 넘겨 실제 GitHub 저장소의 단일 브랜치를 HTTPS로 push하는지. 다른 ref가 바뀌지 않는지. |
| 계약 위치 | 계획 v2 7.13절 S1(공통, 교사 게시). 계약 12.3절. |
| 기대 결과 | push가 성공합니다. 잘못된 토큰은 30초 안에 인증 오류로 끝납니다. 토큰은 URL, `.git/config`, 디스크에 남지 않습니다. |

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### S8. `public_repo`로 fork 생성, PR 생성, 병합 뒤 새 PR

| 칸 | 내용 |
|---|---|
| 확인할 것 | (가) OAuth App의 device flow 토큰(범위 `public_repo`)으로 운영자의 공개 저장소를 fork하고(`POST /repos/{o}/{r}/forks`), fork 준비를 기다린 뒤 Git Data API로 fork 브랜치에 commit하는지. (나) 같은 토큰으로 `main`을 향한 PR을 열고 갱신하는지. (다) 병합된 PR의 같은 브랜치에서 새 PR을 열 수 있는지(VA-C35). 안 될 때 브랜치를 `main` tip에서 다시 만드는 복구가 되는지. (라) 기존 fork가 있을 때 `POST /forks`의 응답으로 구분되는지, `GET /repos/{o}/{r}`로 확인해야 하는지. |
| 계약 위치 | 계약 11.5절 쓰기 경로와 미검증 표, 18.2절 S8과 "추가". 계획 v2 7.13절. |
| 기대 결과 | (가) fork가 202로 만들어지고 몇 초 안에 읽힙니다. blob, tree, commit, ref 호출이 성공합니다. (나) PR이 열리고 열린 PR이 있는 동안 push가 PR을 갱신합니다. (다) 새 PR이 열리거나, 실패하면 복구가 같은 결과를 냅니다. (라) 기존 fork는 `GET`으로 확인해야 합니다. `public_repo`로 부족하면 `repo` 범위가 필요하다고 기록합니다. |

- 결과: 확인
- 대안: (불일치일 때만 적습니다)
- 증거: 2026-12-17 실제 GitHub 관찰입니다(증거 파일은 소유자의 로컬 `evidence` 폴더에 있습니다).
  - 만료를 끈 두 번째 OAuth App으로 장치 코드 흐름을 돌렸습니다. 코드 요청은 200이었습니다.
  - 승인 뒤 범위는 `public_repo`뿐이었습니다. access token에 `expires_in`과 refresh token이 없었습니다. 만료 없는 토큰입니다.
  - 만료를 켠 첫 번째 앱은 `expires_in` 28800초와 refresh token을 함께 줬습니다. 만료 옵션은 등록 때 정한 값이 그대로 적용됩니다.
  - 비밀값 없이 보낸 refresh 요청(`client_id`와 자리표시 값만)은 HTTP 200에 본문 `error=incorrect_client_credentials`였습니다. refresh에는 client secret이 필요하다는 가정이 확인됐습니다. 그래서 만료를 끄기로 했습니다.
  - `GET /user`가 숫자 id를 돌려줬습니다. 운영자 저장소의 공개 조회는 200이었습니다.
  - `POST /forks`(`default_branch_only`)는 202였고 fork는 1회 폴링 뒤 읽혔습니다.
  - 같은 `POST /forks`를 다시 보내도 오류 없이 202와 같은 fork 이름이 왔습니다. 그래서 기존 fork는 `GET`으로 확인해야 합니다.
  - Git Data API로 blob, tree, commit이 201이었고 `force=false` ref 갱신이 200이었습니다.
  - 빨리 감기가 아닌 갱신은 422 `Update is not a fast forward`였습니다. PR 열기는 201이었습니다.
  - 두 번째 커밋 직후 읽은 PR head는 아직 옛 커밋이었고, 약 2초 뒤에 새 커밋이 됐습니다. 전파 지연은 약 2초입니다.
  - 그 뒤 운영자의 `merge_method=merge` sha 고정 병합은 200이었습니다.
  - 병합 뒤 같은 브랜치에 새 커밋을 올리고 새 PR을 열면 201이었습니다(VA-C35 확인).
  - fork의 `merge-upstream`은 200 `Successfully fetched and merged from upstream`, `merge_type`은 `merge`였습니다.
  - 병합 뒤 브랜치를 `main` tip으로 되돌리는 복구(force)는 200이었습니다.
  - 학습자 토큰의 권한은 `public_repo`뿐이었습니다(같은 신뢰 경계).
  - 추가 관찰 1. 운영자 `main`이 앞서 나간 뒤 뒤처진 fork에서 운영자 sha로 ref를 만들면 422 `Reference update failed`가 났습니다. 같은 호출이 다른 때는 201이었습니다. 조건이 일정하지 않으므로 앱은 둘 다 처리해야 합니다. fork 자신의 `main` tip에서 만들고 merge-upstream으로 따라잡습니다.
  - 추가 관찰 2. 새 ref를 만든 직후 ref 읽기가 404인 경우가 있었습니다. 전파 지연입니다. 앱은 짧게 재시도하며, 이 재시도는 wave12 이전 커밋에 반영됐습니다.

### S12. askpass와 Keychain

| 칸 | 내용 |
|---|---|
| 확인할 것 | 교사 게시에서 시스템 git 대신 임시 askpass를 쓸 때 토큰이 macOS Keychain에 남지 않는지. |
| 계약 위치 | 계획 v2 1.15절 인증, 7.13절 S12. |
| 기대 결과 | `credential.helper`를 끄고 임시 askpass를 쓰면 Keychain에 항목이 생기지 않습니다. 임시 파일은 종료 때 지워집니다. |

- 결과: 미확인
- 대안: (불일치일 때만 적습니다)
- 증거: (아직 없음)

### K1. PR 병합 API의 `sha` 고정과 `merge-async`

| 칸 | 내용 |
|---|---|
| 확인할 것 | (가) `PUT /repos/{o}/{r}/pulls/{n}/merge`에 `merge_method=merge`와 검증한 head `sha`를 주면, head가 바뀐 PR이 409로 거부되는지. (나) `schedule` 폴러가 `GITHUB_TOKEN`(contents 쓰기, pull-requests 쓰기)으로 fork PR을 병합할 수 있는지(CG-C37). 안 되면 필요한 토큰의 종류. (다) 비동기 병합 API(`merge-async`)를 쓸지. |
| 계약 위치 | 계약 11.5절 검증기 7항, 18.2절 K1. |
| 기대 결과 | (가) head가 바뀌면 409입니다. 같으면 병합됩니다. (나) 병합됩니다. 아니면 운영자 PAT나 App 토큰이 필요하다고 기록합니다. ASSUMPTION: 도구는 `schedule` 대신 `workflow_dispatch`로 workflow를 돌립니다. 두 이벤트에서 `GITHUB_TOKEN` 권한이 같다는 것은 가정이며, `schedule`에서의 병합은 K3의 관찰이 쌓인 뒤 소유자가 실행 기록으로 확인합니다(CG-C37). (다) 동기 API로 충분한지 기록합니다. |

- 결과: 불일치(대안 기록)
- 대안: 계약 본문은 고치지 않습니다. 차이는 상태 코드뿐이고 거부 동작은 같습니다.
  1. 앱과 검증기는 병합 거부를 405와 409 모두 "PR을 다시 읽고 재시도"로 처리합니다. 상태 코드 하나만 기대하지 않습니다.
  2. 병합 응답이 약 3초라 동기 병합 API로 충분합니다. 비동기 병합(`merge-async`)은 쓰지 않습니다.
  3. 저장소 기본 `GITHUB_TOKEN` 권한이 read이므로 검증기 workflow 파일이 `permissions`로 contents와 pull-requests 쓰기를 직접 요청해야 합니다.
- 증거: 2026-12-17 실제 GitHub 관찰입니다.
  - 운영자가 Contents API로 검증기 파일(`.github/workflows/validate-records.yml`, `tools/validate.pyz` 등)을 올렸습니다. gh OAuth 토큰(범위 `repo`와 `workflow`)으로 성공했습니다.
  - 옛 head sha로 병합을 요청하자 계약이 기대한 409가 아니라 405 `Pull Request is not mergeable`이었습니다. 거부는 확인됐고 상태 코드만 다릅니다.
  - 현재 head sha로 병합하면 200이었고 응답은 약 3초였습니다.
  - `workflow_dispatch`는 204였고 실행은 22초 만에 completed와 success로 끝났습니다. 대기는 0초였습니다.
  - 유효한 PR은 `GITHUB_TOKEN`이 병합했습니다(`pr_merged` true).
  - 학습자 폴더 밖 파일을 바꾼 PR은 `rejected` 라벨과 `E_PATH` 코멘트 1개를 받았습니다.
  - 저장소 기본 `GITHUB_TOKEN` 권한은 read였습니다. workflow 파일이 `permissions`로 쓰기를 직접 요청했습니다. `can_approve_pull_request_reviews`는 false였습니다.
  - workflow 트리거는 `schedule`과 `workflow_dispatch`뿐이고 `pull_request_target`은 쓰지 않습니다.
  - 병합은 `workflow_dispatch` 실행에서 봤습니다. `schedule` 실행에서의 병합은 이 항목에서 보지 못했습니다.

### K2. 공개 저장소 ruleset과 `GITHUB_TOKEN` 우회

| 칸 | 내용 |
|---|---|
| 확인할 것 | 공개 저장소의 Free 플랜 ruleset으로 `main`의 force-push와 삭제를 막으면서, 병합 주체(`GITHUB_TOKEN`)가 PR 병합은 할 수 있는지. 우회 목록에 `GITHUB_TOKEN`이 들어가는지. 도구의 K2는 우회 목록이 빈 ruleset(`deletion`, `non_fast_forward`) 아래에서 OPS 토큰의 병합만 시험합니다. `GITHUB_TOKEN`의 병합은 K1의 workflow 단계가 같은 ruleset 아래에서 보여 줍니다. |
| 계약 위치 | 계약 11.5절 성질, 18.2절 K2. |
| 기대 결과 | force-push와 삭제는 막힙니다. 병합 API는 통과합니다. 우회 목록이 필요하면 그 방법을 기록합니다. ASSUMPTION: 이 두 규칙은 병합 commit(빨리 감기 갱신)을 막지 않을 것으로 가정합니다. 가짜 서버가 그렇게 동작할 뿐이며 실제 GitHub의 응답은 보지 못했습니다. |

- 결과: 확인
- 대안: (불일치일 때만 적습니다)
- 증거: 2026-12-17 실제 GitHub 관찰입니다.
  - ruleset(`deletion`, `non_fast_forward`) 생성은 201이었습니다.
  - 운영자 `main`의 강제 푸시는 422 `Cannot force-push to this branch`였습니다.
  - `main` 삭제는 422 `Cannot delete the default branch`였습니다.
  - 규칙이 있는 상태에서도 운영자의 PR 병합은 200이었습니다.

### K3. `schedule` workflow의 지연과 60일 비활성화

| 칸 | 내용 |
|---|---|
| 확인할 것 | 10분 간격(검증기 템플릿의 `*/10 * * * *`; 계약은 최소 5분) `schedule`의 실제 지연과 누락. 60일 비활성화가 병합 같은 저장소 활동으로 미뤄지는지. `pull_request_target` 허용 정책을 Free 플랜에서 만들 수 있는지(VA-C33). |
| 계약 위치 | 계약 11.5절 검증기 1-3항, 18.2절 K3. |
| 기대 결과 | 7일 관찰에서 지연의 분포를 기록합니다. 누락이 있어도 검증기는 멱등이라 결과가 같습니다. 60일 규칙은 문서 확인으로 갈음하고, 관찰은 1주일만 합니다. |

- 결과: 확인
- 대안: (불일치일 때만 적습니다)
- 증거: 2026-12-17 실제 GitHub 관찰입니다. 간격은 표본이 부족합니다.
  - workflow의 상태는 active였고 트리거는 `schedule`과 `workflow_dispatch`뿐이었습니다.
  - cron은 `*/10`인데 `schedule` 실행 2회의 간격이 2319초(약 39분)였습니다.
  - 표본 간격이 1개뿐이라 평균과 분포는 모릅니다.
  - 신규 공개 저장소라서 지연이 컸을 수 있습니다. 추측입니다.
  - 설계 영향: 학습자 PR 병합이 40분 이상 걸릴 수 있습니다. 앱 동기화 화면에 이 점을 안내합니다.
  - 제안(아직 구현 안 됨): 운영자 앱에 `workflow_dispatch` 즉시 실행 버튼을 둡니다.
  - 7일 관찰과 60일 비활성화 규칙은 아직 관찰하지 못했습니다.

## 종합

모든 항목의 결과가 정해지면 이 절을 채웁니다. 검사 스크립트는 이 절을 읽지 않습니다.

| 항목 | 결과 | 계약 변경 필요 여부 | 담당 | 반영 위치 |
|---|---|---|---|---|
| S1 |  |  |  |  |
| S8 |  |  |  |  |
| S12 |  |  |  |  |
| K1 |  |  |  |  |
| K2 |  |  |  |  |
| K3 |  |  |  |  |

`불일치(대안 기록)`가 있으면 계약 14.2절의 절차로 계약과 계획을 고칩니다. 불일치가 프로필 P 전체를 막는다고 판단되면 소유자가 프로필 선택을 다시 검토합니다. 이 결정은 이 문서가 하지 않습니다.
