# GitHub spike 계정 준비 체크리스트

계정은 2개입니다. 새로 만드는 것은 머신 계정 1개뿐입니다. 이 문서는 클릭 순서대로 따라 하는 안내입니다. 시험 항목과 절차는 `github-contract.md`에 있습니다.

## 결정 (2026-12-17)

| 역할 | 계정 | 새로 만드는가 | 하는 일 |
|---|---|---|---|
| `OPS` (운영자) | 새 **머신 계정** | 예 | 비공개 리포와 GitHub App을 소유합니다. 사람이 로그인하지 않을 때 App 키로 자동 실행됩니다. |
| `LEARNER` (학습자) | 소유자의 기존 개인 계정 | 아니오 | 브라우저에서 로그인 승인(device flow)만 누릅니다. 아무것도 만들거나 설치하지 않습니다. |

근거는 GitHub 이용약관 B절입니다. 무료 계정은 한 사람당 1개입니다. 예외로 머신 계정 1개를 더 둘 수 있습니다. 머신 계정은 사람이 직접 만들고 자동화 작업에만 씁니다.
출처: [GitHub Terms of Service](https://github.com/github/docs/blob/main/content/site-policy/github-terms/github-terms-of-service.md)

## 하면 안 되는 것

1. 세 번째 계정을 만들지 않습니다.
2. 개인 계정으로 App, 리포, 시험 데이터를 만들지 않습니다.
3. 머신 계정을 사람 계정처럼 일상 작업에 쓰지 않습니다.
4. 이메일 주소, 비밀번호, 복구 코드를 저장소 어디에도 쓰지 않습니다.
5. 토큰과 `.pem` 키를 저장소 안에 두지 않습니다.

## 1단계. 브라우저 준비 (약 5분)

1. 브라우저 프로필 2개를 만듭니다. 또는 일반 창 1개와 시크릿 창 1개를 씁니다.
2. 프로필 이름을 `OPS`와 `LEARNER`로 붙입니다. 두 계정이 섞이지 않게 하는 용도입니다.
3. `LEARNER` 프로필에서 개인 계정에 로그인한 상태인지 확인합니다.

확인: 두 창에 서로 다른 계정이 보입니다.

## 2단계. 머신 계정 만들기 (약 10분)

1. `OPS` 프로필에서 `https://github.com/signup`을 엽니다.
2. 이메일은 개인 계정과 다른 주소를 씁니다. GitHub는 한 이메일을 한 계정에만 허용합니다.
3. 개인 계정에 이미 쓰는 주소이면 별칭 주소(`아이디+spike@gmail.com` 형태)를 시도합니다. **추측입니다:** 별칭이 통과할 것으로 봅니다. 확인하지 못했습니다.
4. 이름은 용도가 보이게 짓습니다. 예: `sunreeview-spike-ops`. 사용 가능 여부는 가입 화면에서 확인합니다.
5. 이메일 인증 메일을 열어 인증합니다.
6. Settings, Profile의 소개(Bio)에 "Machine account for testing sunReeview. Operated by the repository owner."를 씁니다. 이 계정이 머신 계정임을 밝히는 용도입니다.
7. Settings, Password and authentication에서 2단계 인증을 켭니다. 복구 코드는 비밀번호 관리자에 둡니다.

확인: `OPS` 프로필에서 새 계정의 프로필 페이지가 열립니다.

## 3단계. 준비 절차 이어가기

`github-contract.md`의 1절을 따릅니다. 순서는 아래와 같습니다.

1. 1.2절: `SPIKE_DIR`를 `~/.sunreeview-spike`로 만듭니다. `/tmp`가 아닙니다.
2. 1.3절: `OPS`로 GitHub App을 등록하고 개인 키를 받습니다.
3. 1.4절: 임시 비공개 리포를 만들고 합성 데이터를 넣습니다. 리포 이름은 `sunreeview-spike`로 시작해야 합니다.
4. App을 `OPS` 계정에 설치합니다. 리포는 임시 리포 하나만 고릅니다.
5. `LEARNER`는 설치하지 않습니다. S7에서 `LEARNER` 프로필로 코드 승인만 합니다.

## 4단계. 끝난 뒤 정리

1. `OPS`에서 App을 삭제합니다. 키와 secret이 함께 무효가 됩니다.
2. 임시 리포를 지웁니다.
3. `LEARNER` 계정의 Settings, Applications, Authorized GitHub Apps에서 이 App의 승인을 취소합니다.
4. `SPIKE_DIR`를 지우고 클립보드를 비웁니다.
5. 머신 계정은 지우지 않아도 됩니다. Phase 4의 e2e에서 다시 씁니다.

## 모르는 것

- 머신 계정을 만들 때 별칭 이메일이 통과하는지는 확인하지 못했습니다.
- GitHub App이 `Any account` 설치로 등록되어야 `LEARNER`의 device flow가 되는지는 시험에서 확인합니다.
- K6이 개인 계정(`LEARNER`)의 요청 한도에 영향을 주는지는 확인하지 못했습니다. 한도는 App과 토큰 단위일 것으로 보지만 **추측입니다.**
