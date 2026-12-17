# 위임 결정 5~12 제안 (계획 v2 입력)

작성일: 2026-12-17.
대상: `docs/design/anki-port-plan.md` 4부의 결정 5~12.
상태: 결정 5~10, 12는 위임 제안입니다. 결정 11은 열린 항목입니다.
위임 결정은 사용자가 언제든 바꿀 수 있습니다.
이 문서는 법률 자문이 아닙니다.

## 0. 읽는 법

### 0-1. 근거 표기

| 표기 | 가리키는 곳 |
|---|---|
| `V1:<행>` | `docs/design/anki-port-plan.md`의 행 번호 |
| `DEC` | `docs/design/decisions.md` |
| `TR:<ID>` | `docs/research/plan/v2-triage.json`의 항목 ID |
| `OW` | `docs/research/field-research/oracle-wheel.json` |
| `PK`, `PKV` | `r2-research-packaging.json`, `r2-verify-packaging.json` |
| `AU`, `AUV` | `research-auth.json`, `verify-auth.json` |
| `GA` | `r2-research-git-automation.json` |
| `PRF-AP`, `PRF-AM`, `PRF-VA` | `private-repo-flow.json`의 `access-paths`, `auto-merge`, `validator` (claim ID는 c번호 또는 C번호) |
| `AM07` | `docs/research/anki-maps/07-import-export.json` |

근거가 없는 문장은 "추측입니다:"로 시작합니다.
확인하지 못한 항목은 "미검증"으로 적습니다.
이번 작업은 읽기 전용입니다. 실행과 GitHub 호출은 하지 않았습니다.

### 0-2. 전송 프로필 R과 P

**[사용자 선택 대기]** 사용자는 아직 R과 P 중 고르지 않았습니다.
v2는 R을 기준선으로 쓰고 P를 같은 깊이의 대안으로 씁니다.

| 항목 | 프로필 R (기준선) | 프로필 P (대안) |
|---|---|---|
| 운영자 리포 | 비공개 | 공개 |
| 학습자 권한 | 리포 권한 없음 | 리포 권한 없음, 자기 fork만 씀 |
| 쓰기 경로 | client가 relay에 HTTPS 업로드 | client가 fork의 장기 브랜치에 push, 동기화마다 PR |
| 병합 | relay가 검증 후 병합 | 신뢰된 검증기가 검증 후 자동 병합 |
| 덱 읽기 | relay 경유 (별도 경로) | 공개 upstream을 git으로 fetch |
| 서버 운영 | relay 1개 필요 | 필요 없음 |
| 학습 기록 공개 범위 | 운영자만 | 누구나 읽음 |

근거는 `PRF-AP` 옵션 (1)(3), `PRF-AM` 옵션 A와 B, `PRF-VA` 옵션 A입니다.
무료 플랜 비공개 리포에는 auto-merge, branch protection, rulesets가 없습니다 (`PRF-AM` C1, `PRF-AP` c9, c10, c16).
병합된 PR은 끝나므로 "장기 PR 1개"는 성립하지 않습니다 (`PRF-AM` 결론).

두 프로필에서 같은 것은 두 가지입니다.
- 폴더 구조는 `DEC` 결정 1의 `learners/<github-id>/` 구조입니다.
- 이벤트 형식은 월별 append-only JSONL입니다.

P는 `DEC` 결정 2.6과 충돌합니다.
공개 리포에서는 다른 학습자가 서로의 학습 기록을 읽습니다 (`PRF-VA` 옵션 A 단점).
그래서 P는 학습 기록 공개에 동의한 사용자에게만 맞습니다.

## 1. 요약

| 번호 | 주제 | 제안 | 상태 |
|---|---|---|---|
| 5 | Python 의존성과 git | 최소 3.12, 빌드 3.14, zstd는 adapter 1개, Rust 필수 의존 없음, dulwich 단일 경로, git 번들 안 함 | delegated |
| 6 | 대상 OS와 서명 | macOS arm64 우선, Intel 최선 노력, Windows x64, Linux 최선 노력. 외부 배포 전에 macOS와 Windows 서명 | delegated |
| 7 | GitHub 인증과 호스트 | device flow 사용자 토큰, 만료 토큰과 refresh 필수, GitHub.com만 지원 | delegated |
| 8 | 인력과 일정 | 사람 1명과 AI worker 병렬. 공수와 달력 기간을 분리. 순차 일정이 약속 | delegated |
| 9 | 스케줄러 | 학습자가 소유. parity 게이트 통과 전 SM-2 기본, 통과 후 FSRS-6 0.9 기본 | delegated |
| 10 | 첫 릴리스 범위 | 학습자 콘텐츠 읽기 전용, .apkg 단방향 가져오기, overlay와 내보내기는 이후 | delegated |
| 11 | 법적 검토 | 질문 목록과 임시 안전장치만 제시 | open |
| 12 | 제품 범위 | 문자열 catalog, 영어 완성에 한국어 일부, UI 호스팅 없음, OS 사용자당 프로필 1개 | delegated |

## 2. 결정 5. Python 의존성과 git 구현

**[사용자 선택 대기]** git 구현의 쓰기 경로는 R과 P에서 달라집니다.

### 2-1. 제안

1. `requires-python`을 `>=3.12`로 올립니다. 빌드는 3.14에 고정합니다. 3.15는 실패를 허용하는 CI 작업입니다.
2. zstd는 adapter 모듈 1개로 감쌉니다. 3.14 이상이면 표준 라이브러리를 쓰고, 아니면 선택 extra `zstandard`를 씁니다.
3. 런타임 필수 의존성에 Rust로 만든 wheel을 두지 않습니다. 선택 가속 모듈은 허용합니다.
4. 웹 스택은 Starlette, uvicorn(h11), Jinja2입니다. FastAPI와 pydantic은 쓰지 않습니다.
5. git은 dulwich 단일 경로입니다. git 바이너리를 번들하지 않고 사용자 설치도 요구하지 않습니다.
6. dulwich의 merge와 rebase는 쓰지 않습니다. 그래서 `merge3`도 넣지 않습니다.

### 2-2. 세부 표

| 항목 | 값 | 근거 |
|---|---|---|
| 현재 상태 | `requires-python >=3.11`, `.python-version` 3.11, `dependencies = []` | `pyproject.toml`, `.python-version` 직접 읽음 |
| 최소 Python | 3.12 | 3.11은 2027-10-31 EOL (`PK`, 제3자 endoflife.date). TR:R-pkg-3 |
| 빌드 Python | 3.14 | PyInstaller 6.22.3 onedir 빌드가 3.14.6에서 25초에 성공 (`PK`) |
| 3.15 | 선택 CI | PyInstaller 6.21.0부터 3.15 지원 (`PK`). 핀은 모두 3.16 미만 (`PKV`) |
| oracle venv | 3.13 고정, `anki==26.11` | wheel은 cp310-abi3. 3.15 호환은 미검증 (`OW` conditions) |
| zstd | adapter 1개 | 표준 zstd는 3.14부터 존재 (`AM07` risks). V18 가져오기에 필요 (TR:H5) |
| C 확장 | `zstandard`는 선택 extra만 | V1:250은 C 확장을 `zstandard` 하나로 한정 |
| Rust 원칙 | 필수 의존만 제한 | V1:1042 위험 행. dulwich의 Rust 모듈은 선택 가속 (`GA`) |
| 웹 스택 | Starlette + uvicorn(h11) + Jinja2 | V1:238-240. pydantic-core는 Rust 기반이고 universal2 wheel이 없음 (`PK`). TR:R-pkg-2 |
| git 라이브러리 | dulwich `~=1.2` | 1.2.22 검증. py3-none-any wheel, Apache-2.0 OR GPL-2.0-or-later (`GA`, V1:1953) |
| 금지 호출 | `porcelain.rebase`, dulwich merge | rebase 뒤 working tree와 index가 낡아 다른 장치 파일을 지울 수 있음 (`GA`, V1:1974) |
| push 규칙 | `ref_status` 검사, push 뒤 fetch, 넓은 `Exception` 처리 | V1:1912-1919, TR:F8, TR:F9 |
| git 바이너리 | 번들 안 함 | GPL-2.0-only 의무가 생김 (V1:2486). 결정 11 참조 |

### 2-3. 프로필별 git 사용 위치

| 위치 | 프로필 R | 프로필 P |
|---|---|---|
| 학습자 client 쓰기 | dulwich push가 HTTPS 업로드(`urllib`)로 바뀜. git 불필요 | dulwich로 fork의 장기 브랜치에 push. PR은 REST로 생성 |
| 학습자 client 덱 읽기 | relay의 읽기 API. 학습자는 비공개 리포를 읽을 수 없음 | 공개 upstream을 dulwich로 fetch |
| 학습자 client 내 기록 복원 | relay의 읽기 API (새 장치에서 재구축) | 자기 fork에서 fetch |
| 교사 게시 흐름 | dulwich로 운영자 리포에 push | 같음 |

- R의 읽기 경로는 제안입니다. relay가 설치 토큰으로 GitHub에서 읽고, 학습자 신원과 `roster.yml` 등재를 확인한 뒤 응답합니다.
- 노트가 파일 1개씩이므로 Contents API는 쓰지 않습니다. 디렉터리당 1,000개 한도가 있습니다 (TR:R-prior-4).
- archive 다운로드로 읽는 방법은 미검증입니다. 설치 토큰으로 비공개 리포 tarball을 받을 수 있는지 확인하지 못했습니다.
- ghu_ 토큰을 git HTTPS 비밀번호로 쓸 수 있는지는 공식 문서에서 확인하지 못했습니다 (`PRF-AP` c40). R은 이 경로를 쓰지 않습니다.
- P의 clone은 git보다 dulwich가 약 4.5배 느립니다. 10k 파일에서 1.4초 대 6.4초입니다 (V1:1979, V1:1998).
- 교사 게시는 dulwich를 쓰므로 dulwich는 R에서도 번들에 들어갑니다. 설치 크기는 4.8 MB입니다 (`GA`).

### 2-4. 전송 계층 다이어그램

노드 15개, 간선 20개, 분기 노드 7개입니다.
정상 경로는 T1에서 T13까지입니다. 실패 경로는 T14와 T15로 갑니다.

```
[T1] 이벤트 기록 (로컬 JSONL, fsync)
 └──> [T2] 동기화 시점 (학습 중 10분, 세션 종료)
       └──> [T3] 동의와 로그인 확인
             ├── 로그인 실패 ──> [T14] 로컬 큐 보관
             │                    └──> [T2] (다음 시점에 재시도)
             └── 통과 ──> [T4] 프로필 분기
                   ├── R ──> [T5] HTTPS로 relay에 업로드
                   │         ├── 네트워크 실패 ──> [T14]
                   │         └── 전송됨 ──> [T6] relay가 token으로 숫자 id 확인
                   │               ├── 401 또는 만료 ──> [T14]
                   │               └── 확인됨 ──> [T7] relay가 경로와 append-only 검증
                   │                     ├── 거부 ──> [T15] 거부 표시, 운영자 확인 대기
                   │                     └── 통과 ──> [T8] relay가 learner 브랜치에 commit
                   │                           └──> [T12] main에 merge commit
                   └── P ──> [T9] dulwich로 fork 장기 브랜치에 push
                             ├── 오프라인 또는 거절 ──> [T14]
                             └── 정상 ──> [T10] REST로 PR 생성
                                   └──> [T11] 신뢰된 검증기가 검증
                                         ├── 거부 ──> [T15]
                                         └── 통과 ──> [T12]
[T12] ──> [T13] 완료 (원격 상태 갱신)
```

```mermaid
flowchart TD
    T1["T1 이벤트 기록 (로컬 JSONL, fsync)"]
    T2["T2 동기화 시점 (학습 중 10분, 세션 종료)"]
    T3["T3 동의와 로그인 확인"]
    T4["T4 프로필 분기"]
    T5["T5 HTTPS로 relay에 업로드"]
    T6["T6 relay가 token으로 숫자 id 확인"]
    T7["T7 relay가 경로와 append-only 검증"]
    T8["T8 relay가 learner 브랜치에 commit"]
    T9["T9 dulwich로 fork 장기 브랜치에 push"]
    T10["T10 REST로 PR 생성"]
    T11["T11 신뢰된 검증기가 검증"]
    T12["T12 main에 merge commit"]
    T13["T13 완료 (원격 상태 갱신)"]
    T14["T14 로컬 큐 보관"]
    T15["T15 거부 표시, 운영자 확인 대기"]
    T1 --> T2
    T2 --> T3
    T3 -->|로그인 실패| T14
    T14 -->|다음 시점에 재시도| T2
    T3 -->|통과| T4
    T4 -->|R| T5
    T5 -->|네트워크 실패| T14
    T5 -->|전송됨| T6
    T6 -->|401 또는 만료| T14
    T6 -->|확인됨| T7
    T7 -->|거부| T15
    T7 -->|통과| T8
    T8 --> T12
    T4 -->|P| T9
    T9 -->|오프라인 또는 거절| T14
    T9 -->|정상| T10
    T10 --> T11
    T11 -->|거부| T15
    T11 -->|통과| T12
    T12 --> T13
```

### 2-5. 이유

- R에서는 클라이언트가 git 없이 동작하므로, git 설치 문제가 학습자 쪽에서 사라집니다. Apple git은 Command Line Tools가 있어야 동작합니다 (`PKV`).
- P와 교사 게시에는 git이 필요합니다. dulwich는 설치 의존이 없고 번들 크기가 작습니다.
- merge3를 빼면 GPL-2.0-or-later 의존 하나가 줄어듭니다. dulwich의 merge와 rebase만 merge3를 요구합니다 (`GA`).
- zstd adapter는 3.14 빌드 번들에서 C 확장을 없앨 수 있습니다. 단 PyInstaller가 표준 zstd 모듈을 수집하는지는 미검증입니다.
- Starlette를 유지하면 pydantic-core 문제가 사라집니다. 연구의 측정 빌드는 FastAPI를 썼으므로 번들 크기 41 MB는 그대로 쓰지 않습니다 (`PK`).

### 2-6. 되돌리기

- zstd adapter: 쉽습니다. 한 모듈을 바꾸면 됩니다.
- Python 최소 버전: 올리기는 쉽고 내리기는 CI 행렬이 늘어납니다.
- dulwich 단일 경로: 보통입니다. `Transport` 인터페이스 뒤에 두면 시스템 git으로 바꿀 수 있습니다.
- git 번들: 쉽습니다. 나중에 추가해도 인터페이스가 같습니다.

### 2-7. 남은 위험

- 토큰 인증 단일 브랜치 HTTPS push는 실제 GitHub에서 시험하지 못했습니다 (`PKV` remaining_risks, V1:1978). 로컬 mock만 통과했습니다.
- dulwich가 실패하면 대체 순서는 두 가지입니다. 시스템 git을 감지해 안내하거나, Windows에서 MinGit을 번들합니다. 번들 시 결정 11의 의무가 생깁니다.
- git에 토큰을 줄 때는 `-c credential.helper=`로 helper를 끄고 transient askpass를 씁니다. 기본 helper가 토큰을 Keychain에 저장하는 것을 재현했습니다 (`AUV`).

## 3. 결정 6. 대상 OS와 서명 예산

### 3-1. 제안

1. 개발 중에는 서명하지 않습니다. CI는 3개 OS에서 빌드하고 smoke test만 합니다.
2. 외부 배포 전에는 macOS 서명과 공증, Windows 서명을 모두 합니다. 이 두 지출은 사용자 승인이 필요합니다.
3. macOS는 arm64와 x86_64 DMG를 따로 만듭니다. universal2는 만들지 않습니다.
4. Windows는 x64만 지원합니다. Linux는 tarball 또는 `.deb`와 브라우저 대체 실행으로 최선 노력만 합니다.
5. Flatpak과 AppImage는 첫 릴리스에서 뺍니다.

### 3-2. 대상별 정책

| 대상 | 정책 | 근거 |
|---|---|---|
| macOS arm64 | 1순위. Developer ID 서명, notarytool 공증, staple, DMG | `PK` macOS 절. 99 USD/년 |
| macOS Intel | 최선 노력 DMG. 러너 종료 전에 재평가 | `macos-15-intel` 종료 제안 2027-08 ~ 2027-11, 미검증 (`PKV`) |
| Windows x64 | onedir + 설치 프로그램. 서명 필수. WebView2 감지와 설치 | Smart App Control이 미서명 바이너리를 막을 수 있음 (`PKV`) |
| Windows arm64 | 지원 안 함 | pythonnet와 WebView2 수집을 이 아키텍처에서 확인하지 못함. 미검증 |
| Linux x64 | ubuntu-22.04에서 만든 tarball 또는 `.deb`. 브라우저 대체 실행 | `PKV` Linux 절 |
| Flatpak, AppImage | 제외 | pywebview GTK는 GTK3와 WebKit2 4.1에 고정. GNOME 52 계열에는 4.1이 없음 (`PKV`) |
| Mac App Store | 제외 | AGPL과 약관이 충돌한다고 알려져 있음 (`PK` pitfalls) |
| Microsoft Store | 미평가 | AGPL 호환은 조사하지 않음 (`PK`). 결정 11 질문에 넣음 |

- V1:948의 Phase 3 산출물에는 AppImage가 있습니다. v2에서 지웁니다 (TR:F15).
- universal2를 쓰지 않는 이유는 두 가지입니다. 별도 두 빌드는 lipo로 합칠 수 없습니다. universal2 빌드는 모든 바이너리가 universal2여야 합니다 (`PKV`).

### 3-3. 예산

| 항목 | 연 비용 (USD) | 근거 |
|---|---|---|
| Apple Developer Program | 99 | developer.apple.com/programs (`PK`) |
| Windows: Azure Artifact Signing | 약 120 (월 약 10 USD) | 정확한 가격 미검증 (`PKV`). 문서는 "약 월 10달러" |
| Windows: OV 인증서 | 150 ~ 300 | `PK` |
| 합계 | 219 ~ 399 | 99+120 = 219, 99+300 = 399 |

- EV 인증서는 사지 않습니다. EV도 SmartScreen을 우회하지 못합니다 (`PKV`).
- Artifact Signing은 조직이 12개 국가·지역 묶음에서 쓸 수 있고, 한국이 포함됩니다 (`PKV`).
- 개인은 미국과 캐나다만 가능합니다 (`PKV`). 운영자가 개인이면 OV 인증서 경로입니다.
- 어떤 인증서를 사도 SmartScreen 경고는 몇 주간 뜹니다 (`PKV`).
- 신청 기간은 모르겠습니다. 추측입니다: Phase 2 중반에 신청해야 0.1 전에 끝납니다.

### 3-4. 예산이 승인되지 않을 때

1. macOS와 Linux만 외부 배포하고 Windows는 소스 실행으로 안내합니다.
2. 또는 미서명 빌드를 tester 전용으로 표시합니다. macOS는 Open Anyway 절차를 안내합니다 (`PK`, Apple 102445).
3. Windows 11에서 Smart App Control이 켜져 있으면 미서명 빌드는 실행되지 않을 수 있습니다 (`PKV`).

### 3-5. 릴리스 파이프라인 다이어그램

노드 10개, 간선 15개입니다.
정상 경로는 C1에서 C8까지입니다. 실패 경로는 C9로 갑니다.

```
[C1] tag v* push
 └──> [C2] OS별 빌드
       ├── 실패 ──> [C9] 중단, 로그 확인
       └── 성공 ──> [C3] frozen 바이너리 smoke test
             ├── 실패 ──> [C9]
             ├── 통과, 서명 비밀 없음 ──> [C10] 미서명 산출물 (tester 전용 또는 Linux 최선 노력 표기)
             │                              └──> [C8] Release 업로드 (소스 아카이브 포함)
             └── 통과, 서명 비밀 있음 ──> [C4] 서명
                   ├── 실패 ──> [C9]
                   ├── macOS ──> [C5] 공증
                   │             ├── 거부 또는 timeout ──> [C9]
                   │             └── 승인 ──> [C6] staple, 패키징
                   └── Windows ──> [C6]
                                    └──> [C7] 깨끗한 장치 첫 실행 확인
                                          ├── 경고 또는 차단 ──> [C9]
                                          └── 통과 ──> [C8]
```

```mermaid
flowchart TD
    C1["C1 tag v* push"]
    C2["C2 OS별 빌드"]
    C3["C3 frozen 바이너리 smoke test"]
    C4["C4 서명"]
    C5["C5 공증"]
    C6["C6 staple, 패키징"]
    C7["C7 깨끗한 장치 첫 실행 확인"]
    C8["C8 Release 업로드 (소스 아카이브 포함)"]
    C9["C9 중단, 로그 확인"]
    C10["C10 미서명 산출물 (tester 전용 또는 Linux 최선 노력 표기)"]
    C1 --> C2
    C2 -->|실패| C9
    C2 -->|성공| C3
    C3 -->|실패| C9
    C3 -->|통과, 서명 비밀 없음| C10
    C10 --> C8
    C3 -->|통과, 서명 비밀 있음| C4
    C4 -->|실패| C9
    C4 -->|macOS| C5
    C5 -->|거부 또는 timeout| C9
    C5 -->|승인| C6
    C4 -->|Windows| C6
    C6 --> C7
    C7 -->|경고 또는 차단| C9
    C7 -->|통과| C8
```

### 3-6. CI 요구

- 행렬은 `macos-latest`, `macos-15-intel`, `windows-latest`, `ubuntu-22.04`입니다 (`PK`).
- smoke test는 `NO_WINDOW=1`로 frozen 바이너리를 띄우고 `/health`을 60초 안에 확인합니다 (`PK`).
- 서명 비밀은 tag push에서만 쓰도록 제한합니다 (`PK`).
- macOS 26 러너로 만든 바이너리는 배포 대상 버전을 `otool`이나 `vtool`로 확인합니다 (`PKV`).
- 공증은 몇 분에서 몇 시간 걸릴 수 있어 CI timeout을 넉넉히 둡니다 (`PK`).
- 모든 릴리스에 소스 아카이브와 `LICENSE`, 생성한 서드파티 고지 파일을 넣습니다 (`PK`).

### 3-7. 이유

- 이 앱의 목표는 더블클릭 설치입니다 (D3).
- 추측입니다: 경고 화면은 비기술 학습자에게 장벽입니다. 이탈 비율은 측정하지 않았습니다.
- 개발 중 서명은 비용만 듭니다. 그래서 Phase 3 beta까지 미루고, 서명 코드는 Phase 1 CI 뼈대에 자리만 둡니다.
- Linux는 WebKitGTK 수명 위험 때문에 최선 노력입니다 (`PKV`).

### 3-8. 되돌리기

- 서명 시점: 쉽습니다. CI 비밀만 추가하면 됩니다.
- 인증서 종류 변경: 보통입니다. 새 서명 신원은 Windows 평판을 초기화할 수 있습니다 (`PK`, Microsoft Q&A 근거, 공식 문서 아님).
- Intel 지원 종료: 쉽습니다. 러너 종료는 예고된 일정이 있습니다.
- macOS universal2로 변경: 어렵습니다. 모든 바이너리 wheel을 다시 확인해야 합니다.

### 3-9. 미검증

- Windows와 Linux 빌드는 한 번도 실행하지 않았습니다 (`PK`, `PKV`).
- 서명, hardened runtime entitlements, Gatekeeper 첫 실행은 시험하지 못했습니다. 유료 인증서가 필요합니다 (`PKV`).
- pywebview는 창을 열어 보지 않았습니다. 파일 선택, 다운로드, `http://127.0.0.1` 로딩이 미검증입니다 (`PKV`).
- pywebview는 관리자 1명입니다. 마지막 릴리스는 2026-04-15입니다 (`PK`).
- 첫 실행 10초 지연은 재현되지 않았습니다. 공증된 다운로드로 다시 재야 합니다 (`PKV`).

## 4. 결정 7. GitHub 인증과 호스트

**[사용자 선택 대기]** 인증 방식은 R과 P에서 다릅니다. 공통 규칙은 같습니다.

### 4-1. 제안

1. 로그인은 모두 device flow입니다. client_secret을 코드에 넣지 않습니다.
2. 프로필 R은 GitHub App 사용자 토큰을 씁니다. 이 토큰은 신원 증명용이며 저장소 권한이 없습니다.
3. 프로필 P는 OAuth App 사용자 토큰을 씁니다. 범위는 `public_repo`입니다.
4. 만료 토큰과 refresh를 처음부터 구현합니다. 2027-01-05 이후 새 앱은 만료 토큰만 받습니다.
5. 지원 호스트는 GitHub.com뿐입니다. GitLab과 GitHub Enterprise Server는 지원하지 않습니다.
6. `gh` CLI와 붙여넣는 PAT는 요구하지 않습니다.

### 4-2. 프로필별 비교

| 항목 | 프로필 R | 프로필 P |
|---|---|---|
| 앱 종류 | GitHub App 1개. client와 relay가 같은 앱을 씀 | OAuth App 1개 |
| client가 받는 권한 | 없음. 사용자 토큰의 범위는 항상 빈 값 | `public_repo`. 학습자의 모든 공개 저장소에 쓰기 |
| 토큰의 쓰임 | relay에 신원 증명 (`GET /user`) | fork push와 PR 생성 |
| 토큰이 닿는 곳 | relay (운영자 서버) | GitHub만 |
| git에 토큰 전달 | 없음 | 임시 askpass. helper 끔 |
| 소유 | 운영자 조직 또는 계정 | 프로젝트 조직 권장 |
| 근거 | `PRF-AP` c33 ~ c36, `AU` GitHub App 항목 | `AU` 권고, `AUV` 보정 1~8 |

- R에서 GitHub App의 fork 제약은 문제가 아닙니다. fork를 하지 않기 때문입니다. 이 제약이 v1에서 OAuth App을 고른 이유였습니다 (`AU` 옵션 B).
- GitHub App 사용자 토큰은 앱 권한과 사용자 권한의 교집합입니다 (`PRF-AP` c33). 학습자에게 저장소 권한이 없으므로 토큰으로 저장소를 읽거나 쓸 수 없습니다.
- 추측입니다: 동의 화면에 "이 앱은 당신의 저장소에 접근하지 않습니다"라고 쓸 수 있습니다. 실제 토큰 동작은 시험하지 않았습니다.
- P의 `public_repo`는 학습자의 모든 공개 저장소에 쓰기를 줍니다. 동의 화면과 README에 밝힙니다 (`AU`).
- `public_repo`만으로 fork가 되는지는 증명되지 않았습니다 (`AUV`). 안 되면 `repo` 범위로 올립니다.
- GitHub App의 device flow는 앱 설정에서 켜야 합니다. 같은 설정은 OAuth App에도 있습니다 (`AU`).

### 4-3. 토큰 규칙 (공통)

| 규칙 | 내용 | 근거 |
|---|---|---|
| 만료 | access token 8시간, refresh token 약 6개월 | `PRF-AP` c29, c30 |
| 2027-01-05 | 이날 이후 등록한 앱은 만료 토큰만 받음. 오늘(2026-12-17)부터 19일 뒤 | `PRF-AP` c29, `AUV` |
| 등록 시점 | 이날 전에 등록해도 만료 토큰을 끄지 않음 | 어차피 refresh를 구현해야 함 (`AUV` 권고 2) |
| refresh | 10분 전에 미리, 401을 받으면 즉시 | `AU` 권고 |
| 회전 | refresh token은 1회용. 새 쌍을 먼저 저장한 뒤 씀 | `AU`, `AUV` |
| 잠금 | 앱과 백그라운드 push가 동시에 refresh하지 않도록 파일 잠금 | `AU` pitfalls |
| secret | device flow와 그 refresh는 secret이 필요 없음 | `PRF-AP` c31, c32 |
| 신원 | 토큰을 받을 때마다 `GET /user`로 숫자 id를 다시 확인. login은 쓰지 않음 | `AU` |
| commit 신원 | `<id>+<login>@users.noreply.github.com` | `AU`. 2017-07-18 이전 계정은 확인 필요 (`AUV`) |
| 제한 | 사용자·앱·범위당 live token 10개. 초과하면 가장 오래된 것이 해지됨 | `AUV` |
| user_code | 앱이 코드를 화면에 보이고 "당신이 시작한 로그인입니까"를 묻기 | device flow는 피싱에 취약 (`AU`) |

### 4-4. 보관과 로그아웃

1. 기본 저장소는 OS keyring입니다. 서비스 이름은 `sunreeview`입니다 (`AU`).
2. keyring이 없으면 `NoKeyringError`가 납니다. 이때 기본값은 메모리에만 보관하고 매번 로그인하는 것입니다.
3. 학습자가 명시적으로 켜면 0600 평문 파일에 저장합니다.
   - 연구의 권고는 파일 대체였습니다 (`AU`).
   - refresh token이 약 6개월 유효하므로 옵트인으로 바꿨습니다.
   - 추측입니다: 이 선택이 사용성에 미치는 영향은 측정하지 않았습니다.
4. 로그아웃은 로컬 항목을 지우고 GitHub 연결 설정 페이지를 안내합니다 (`AUV` 권고 4).
5. `POST /credentials/revoke`는 기본으로 쓰지 않습니다. 유출 자격 증명용이고 소유자에게 알림이 갑니다 (`AUV`).
6. 토큰이 공개 리포나 gist에 올라가면 GitHub가 자동으로 해지합니다 (`AU`). 토큰을 working tree와 `.git/config`에 쓰지 않습니다.

### 4-5. 인증 흐름 다이어그램

노드 15개, 간선 21개입니다.
정상 경로는 A1에서 A10까지입니다. 실패 경로는 A9, A14, A15입니다.

```
[A1] 앱 시작
 └──> [A2] 저장된 token 확인
       ├── 없음 ──> [A3] device code 요청
       │             └──> [A4] user_code 표시, 브라우저 열기
       │                   └──> [A5] polling (interval 5초 시작)
       │                         ├── pending 또는 slow_down ──> [A5]
       │                         ├── 승인됨 ──> [A6] token 수신
       │                         │             └──> [A7] GET /user로 숫자 id 확인
       │                         │                   ├── 확인됨 ──> [A8] keyring에 저장
       │                         │                   │             ├── 저장 성공 ──> [A10] 동기화 가능
       │                         │                   │             └── NoKeyringError ──> [A9] 메모리 보관, 옵트인 시 0600 파일
       │                         │                   │                                    └──> [A10]
       │                         │                   └── 실패 ──> [A15] 로그인 실패 안내
       │                         └── expired_token 또는 access_denied ──> [A15]
       │                                                                    └──> [A3] (다시 시도)
       └── 있음 ──> [A11] 만료 10분 전 확인
                     ├── 10분 이상 남음 ──> [A10]
                     └── 10분 미만 또는 401 ──> [A12] refresh 요청
                           ├── 성공 ──> [A13] 새 token 쌍을 먼저 저장
                           │             └──> [A10]
                           └── bad_refresh_token ──> [A14] 재로그인 필요
                                                       └──> [A3]
```

```mermaid
flowchart TD
    A1["A1 앱 시작"]
    A2["A2 저장된 token 확인"]
    A3["A3 device code 요청"]
    A4["A4 user_code 표시, 브라우저 열기"]
    A5["A5 polling (interval 5초 시작)"]
    A6["A6 token 수신"]
    A7["A7 GET /user로 숫자 id 확인"]
    A8["A8 keyring에 저장"]
    A9["A9 메모리 보관, 옵트인 시 0600 파일"]
    A10["A10 동기화 가능"]
    A11["A11 만료 10분 전 확인"]
    A12["A12 refresh 요청"]
    A13["A13 새 token 쌍을 먼저 저장"]
    A14["A14 재로그인 필요"]
    A15["A15 로그인 실패 안내"]
    A1 --> A2
    A2 -->|없음| A3
    A3 --> A4
    A4 --> A5
    A5 -->|pending 또는 slow_down| A5
    A5 -->|승인됨| A6
    A6 --> A7
    A7 -->|확인됨| A8
    A8 -->|저장 성공| A10
    A8 -->|NoKeyringError| A9
    A9 --> A10
    A7 -->|실패| A15
    A5 -->|expired_token 또는 access_denied| A15
    A15 -->|다시 시도| A3
    A2 -->|있음| A11
    A11 -->|10분 이상 남음| A10
    A11 -->|10분 미만 또는 401| A12
    A12 -->|성공| A13
    A13 --> A10
    A12 -->|bad_refresh_token| A14
    A14 --> A3
```

### 4-6. 호스트

- 지원 호스트는 GitHub.com입니다. 이유는 GitHub Enterprise Server의 device flow와 만료 토큰 동작을 조사하지 않았기 때문입니다 (`AU` pitfalls).
- 운영자 리포가 조직 소유일 때, R의 GitHub App은 조직의 OAuth 앱 제한을 받지 않습니다 (`PRF-AP` c36).
- P의 OAuth App은 새 조직의 기본 제한을 받습니다 (`PRF-AP` c37). 운영자가 조직이면 소유자 승인이 필요합니다.
- 학습자가 공개 조직 리포를 개인 계정으로 fork하는 것은 제한을 받지 않습니다 (`AUV`). PR 생성이 제한을 받는지는 미검증입니다.
- 사용자에게 보일 오류를 구분합니다. 이메일 미인증, 플래그된 계정, 조직 제한은 서로 다른 메시지입니다 (`AUV` 권고 6).

### 4-7. R의 relay가 지켜야 할 것

- relay는 사용자 토큰을 저장하지도 로그에 남기지도 않습니다. 추측입니다: 필요한 기간은 요청 1건입니다.
- relay는 `GET /user`로 숫자 id를 얻고, 경로의 `<id>`와 같을 때만 씁니다 (`PRF-AP` 결론 3).
- relay는 토큰이 이 앱의 것인지 확인해야 합니다. 다른 앱이 받은 토큰의 재사용을 막기 위해서입니다. 확인 endpoint는 `POST /applications/{client_id}/token`입니다. 이 endpoint는 미검증입니다.
- relay의 쓰기는 직렬로 처리하고 요청 사이를 1초 이상 둡니다 (`PRF-AP` c24).
- 저장소당 push는 분당 6회가 권장 한도입니다 (`PRF-AP` c23). 콘텐츠 생성 요청은 분당 80회, 시간당 500회입니다 (`AU`).
- 이 한도는 동시 학습자 수에 상한을 만듭니다. 한도가 설치 단위인지 사용자 단위인지는 확인하지 못했습니다. 미검증입니다.
- 그래서 relay는 학습자별 업로드를 모아 한 번에 씁니다. 추측입니다: 상한 인원은 시험으로 정해야 합니다.
- 접근 로그에 IP를 남기지 않습니다. `DEC` 결정 2가 IP를 수집하지 않기로 했기 때문입니다. 호스트별 설정 가능 여부는 미검증입니다.

### 4-8. 이유

- R은 학습자에게 저장소 권한을 주지 않아 `DEC` 결정 2.6을 지킵니다 (`PRF-AP` 옵션 (3)).
- `repo` 범위는 학습자의 모든 비공개 저장소를 열기 때문에 R에서 쓸 이유가 없습니다 (`PRF-AP` 결론 4).
- fine-grained PAT는 outside collaborator가 조직 리포에 쓸 수 없는 공백이 있습니다 (`PRF-AP` c25). 그래서 예비 경로로 두지 않습니다.
- 추측입니다: 조직이 외부 앱을 막아도 R은 신원 증명만 하므로 영향이 작습니다. 실제 차단 여부는 시험하지 못했습니다.

### 4-9. 되돌리기

- 앱 종류: R과 P가 다르므로 프로필 선택이 바뀌면 앱을 새로 등록합니다. 코드 변경은 보통입니다.
- 만료 토큰 구현: 되돌릴 이유가 없습니다. 2027-01-05 이후 신규 앱은 끌 수 없습니다.
- keyring 대체 정책: 쉽습니다. 설정 한 줄입니다.
- GitHub.com 한정: 쉽습니다. 호스트 URL을 설정으로 빼 두면 나중에 늘릴 수 있습니다.

### 4-10. 미검증

- GitHub App 사용자 토큰으로 `GET /user`가 저장소 권한 없이 동작하는지. 호출하지 않았습니다.
- `public_repo`로 fork와 PR 생성이 되는지 (`AUV`).
- OAuth 토큰을 git HTTPS 비밀번호로 쓸 때 사용자 이름 규칙 (`AU`, `AUV`). `x-access-token` 또는 login을 씁니다.
- refresh 회전을 여러 번 실제로 돌렸을 때의 동작. 문서만 읽었습니다 (`AUV`).

## 5. 결정 8. 인력과 일정 모델

**[사용자 선택 대기]** Phase 4의 공수는 R과 P에서 다릅니다.

### 5-1. 모순과 해소

v1 요약은 "개발자 1명과 AI 어시스턴트 기준 197 person-days"라고 합니다 (V1:48, V1:888).
같은 문서의 모든 Phase는 병렬 lane A~E를 전제합니다 (V1:907-975, TR:X12).
v1은 worker 수와 의존 DAG를 적지 않았습니다 (V1:1287, TR:H13).

v2는 두 개념을 분리합니다.

| 개념 | 정의 | 값 |
|---|---|---|
| 공수(effort) | 일의 양. 사람 1명이 AI 보조로 순차 진행했을 때의 일수 | 197일 (±40%) |
| 달력 기간 | 인력 모델에 따라 달라지는 기간 | 아래 5-3 |
| D4 | 작업을 수행하는 방식. Workflow로 병렬 진행 | 인력 수가 아님 |

- 공수 수치는 모두 측정값이 아닙니다 (V1:1033, V1:1312). 내부 일관성만 확인했습니다.
- scope 행 합은 194일이고 Phase 합은 197일입니다. 3일 차이의 원인은 모르겠습니다 (TR:X14, V1:1356).

### 5-2. 제안

1. 인력 모델은 "사람 개발자 1명(소유자이자 통합 담당) + AI worker를 lane별로 병렬"입니다.
2. 계획이 약속하는 달력 기간은 순차 기준입니다. 병렬로 줄어드는 부분은 약속하지 않습니다.
3. Phase 1 종료 시 실측 속도로 다시 추정합니다 (V1:1033 완화 방안).
4. 병렬 모델에서는 Phase마다 통합 예비를 명시합니다. 추측입니다: 초기값은 해당 Phase 공수의 10%입니다.
5. D1(교사가 학습 기록을 읽음)의 전체 구현은 Phase 4에 둡니다. 단 동기화 계약의 spike는 Phase 1로 당깁니다.

### 5-3. 달력 환산

월 근무일을 21.7일(연 260일 ÷ 12)로 가정합니다. 추측입니다: 휴가와 지연은 넣지 않았습니다.

| 범위 | 공수 | 달력 (순차) | ±40% 범위 |
|---|---|---|---|
| P0 (Phase 1~3) | 93일 | 약 4.3개월 | 56 ~ 130일, 2.6 ~ 6.0개월 |
| 전체 (Phase 1~6) | 197일 | 약 9.1개월 | 118 ~ 276일, 5.4 ~ 12.7개월 |

- 시작일을 2027-01-04로 가정하면 P0는 2027-05 중순, 전체는 2027-10 초에 끝납니다. 추측입니다: 시작일은 정해지지 않았습니다.
- Intel 러너 종료 제안일(2027-08 ~ 2027-11)이 전체 일정 안에 들어옵니다 (`PKV`).

### 5-4. lane 병렬의 상한

v1에 lane별 일수가 있는 Phase는 2와 3뿐입니다. 나머지는 환산할 수 없습니다. 미검증입니다.

| Phase | 순차 | 가장 긴 경로 | 통합 예비 10% | 병렬 달력 |
|---|---|---|---|---|
| 2 | 47일 | A 14일 또는 C 14일, 이어서 D 6일 = 20일 | 약 5일 | 약 25일 |
| 3 | 29일 | B 14일 | 약 3일 | 약 17일 |

- Phase 2의 lane 일수는 A 14, B 8, C 14, D 6, E 5입니다. 합계 47입니다 (V1:926-930).
- Lane D는 A, C, E와 cache schema에 의존합니다 (TR:H13, TR:X13). 그래서 가장 긴 경로에 D를 더했습니다.
- Phase 3의 lane A는 10일, B는 14일입니다. C와 D 합은 29에서 역산해 5일입니다. 추측입니다: C와 D의 분배는 v1에 없습니다.
- 병렬 달력은 하한입니다. 사람 1명이 AI worker 3~5개의 결과를 검토하는 시간은 넣지 않았습니다. 추측입니다.
- lane DAG는 v2 본문에서 다시 그립니다 (TR:H13, TR:X13).

### 5-5. D1을 앞당길 것인가

앞당기는 것은 구현 전체가 아니라 위험이 큰 부분입니다.

| 항목 | 위치 | 이유 |
|---|---|---|
| 이벤트 형식과 폴더 구조 | Phase 1에서 확정 | Phase 1 로그 형식을 막는 질문입니다 (V1:2352) |
| 동기화 계약 spike | Phase 1 | GitHub 동작이 모두 미검증입니다 (V1:2504) |
| client 동기화 구현 | Phase 4 | release 0.1은 git 없이 동작합니다 (V1:942) |
| 교사 대시보드 | Phase 4 | 변경 없음 |

- spike는 R용과 P용이 각각 약 3일입니다. 추측입니다: 측정한 값이 아닙니다.
- spike 범위는 `PRF-AM`의 병합 방식 검증, 토큰 인증, 검증기 동작입니다.
- 사용자가 R 또는 P를 고르면 고른 쪽만 남깁니다.

### 5-6. 프로필별 공수 변화

| 프로필 | Phase 4 | 전체 | 근거 |
|---|---|---|---|
| v1 | gitsync 10일 | 197일 | V1:962-970 |
| R | 약 15일 | 197 + 3 + 5 = 205일 | 추측입니다: relay 서비스, 읽기 API, 운영 설정이 추가됨. client의 fork와 worktree 작업은 빠짐 |
| P | 약 12일 | 197 + 3 + 2 = 202일 | 추측입니다: PR 생성, 검증 workflow, 정책 설정이 추가됨. fork discovery와 learner-data worktree는 빠짐 |
| 선택 전 상한 | - | 208일 | 197 + spike 6 + R의 5 |

- 위 수치는 모두 추측입니다. 항목별로 더하고 뺀 값이며 측정이 없습니다.
- v1의 fork discovery와 orphan 브랜치 설계는 폐기 대상입니다 (TR 노트).
- P에서 `pull_request_target`은 2026-12-02부터 공개 저장소에서 기본 차단입니다. 허용 정책을 Free 플랜에서 설정할 수 있는지 미검증입니다 (`PRF-VA`).

### 5-7. 이유

- 사람 1명 기준 순차 일정은 가장 보수적이고 검증 가능합니다.
- 병렬 이득은 lane 의존과 통합 비용에 달려 있습니다. v1은 둘 다 수치가 없습니다.
- D4는 사용자가 확정한 작업 방식입니다 (`DEC`). 이를 지키면서 제품 일정은 약속하지 않는 것이 모순을 닫는 방법입니다.

### 5-8. 되돌리기

쉽습니다. 일정 표기만 바뀝니다.
사용자가 N명 병렬을 확정하면 5-4의 표를 약속으로 승격합니다. 통합 예비 10%는 이때 실측으로 바꿉니다.

## 6. 결정 9. 스케줄러 소유권과 기본값

### 6-1. 제안

1. 알고리즘은 학습자가 소유합니다. 교사는 덱별로 알고리즘을 고정하지 못합니다.
2. 교사는 권장 `desired_retention`을 preset에 둘 수 있습니다. 학습자 patch가 우선합니다 (V1:615, V1:1689).
3. 신규 학습자의 기본값은 SM-2입니다. FSRS parity 게이트를 통과한 릴리스부터 기본값을 FSRS-6, 목표 유지율 0.9로 바꿉니다.
4. 모든 이벤트에 `sched` 값을 기록합니다. 교사 대시보드는 `sched` 값별로 유지율을 나눠 보입니다 (TR:M18).

### 6-2. 게이트

- 게이트 조건은 oracle과의 FSRS 비교입니다. 대상은 이력 수천 건입니다 (TR:H16). 정확한 건수는 Phase 2에서 정합니다.
- 허용 오차는 Phase 2에서 측정한 뒤 `tests/oracle/KNOWN_DIFFS.md`에 적습니다 (V1:936-940).
- 비교 기준은 `anki==26.11` wheel의 출력입니다. py-fsrs는 보조 교차 검증용입니다 (`OW`).
- 게이트 통과 전에는 FSRS를 학습자가 직접 켤 수 있습니다. 이때 UI에 "Anki와 수치가 다를 수 있음"을 표시합니다.

### 6-3. 다이어그램

노드 8개, 간선 10개입니다.
정상 경로는 D1에서 D8입니다. 실패 경로는 D2의 아니오와 D7입니다.

```
[D1] 신규 학습자 첫 실행
 └──> [D2] FSRS parity 게이트를 통과한 릴리스인가
       ├── 아니오 ──> [D3] 기본 SM-2
       │               ├── 변경 안 함 ──> [D8] 이후 이벤트에 sched 값을 기록
       │               └── FSRS로 변경 ──> [D5] 알고리즘 변경
       │                     ├── 복습 이력 있음 ──> [D6] reviews_for_fsrs로 memory state 재계산
       │                     │                       └──> [D8]
       │                     └── 이력 없음 또는 부족 ──> [D7] memory_state_from_sm2로 변환
       │                                                  └──> [D8]
       └── 예 ──> [D4] 기본 FSRS-6, 목표 유지율 0.9
                       └──> [D8]
```

```mermaid
flowchart TD
    D1["D1 신규 학습자 첫 실행"]
    D2["D2 FSRS parity 게이트를 통과한 릴리스인가"]
    D3["D3 기본 SM-2"]
    D4["D4 기본 FSRS-6, 목표 유지율 0.9"]
    D5["D5 알고리즘 변경"]
    D6["D6 reviews_for_fsrs로 memory state 재계산"]
    D7["D7 memory_state_from_sm2로 변환"]
    D8["D8 이후 이벤트에 sched 값을 기록"]
    D1 --> D2
    D2 -->|아니오| D3
    D3 -->|변경 안 함| D8
    D3 -->|FSRS로 변경| D5
    D5 -->|복습 이력 있음| D6
    D6 --> D8
    D5 -->|이력 없음 또는 부족| D7
    D7 --> D8
    D2 -->|예| D4
    D4 --> D8
```

### 6-4. 이유

- Anki는 FSRS를 collection 전역 bool로 둡니다. preset별 값은 params와 desired_retention뿐입니다 (V1:1372, TR:C6, TR:R13). 교사가 덱별로 고정하는 모델은 Anki에 없습니다.
- 학습 기록은 자기 보고입니다 (`DEC` 결정 3). 교사가 알고리즘을 고정해도 학습자가 patch로 덮을 수 있어 강제할 수 없습니다.
- FSRS 동등성은 증명되지 않았습니다 (V1:1035). fsrs-rs 6.6.2 소스는 repo에 없고 py-fsrs는 별개 구현입니다 (`OW`).
- py-fsrs README는 "수치가 Anki와 약간 다를 수 있다"고 적습니다 (`OW`).
- Rust f32와 Python f64의 수치 차이도 있습니다 (V1:1035).
- SM-2는 이미 전부 이식합니다. test_schedv3가 spec이고 apkg 가져오기에 필요합니다 (V1:380).
- FSRS 켜기와 SM-2 대체안이 충돌한다는 지적이 있었습니다 (TR:X17). 게이트가 이 충돌을 닫습니다.
- 출시용 PRNG의 golden 테스트는 결정과 무관하게 추가합니다 (TR:X17).
- Anki의 기본 FSRS 파라미터는 wheel에서 읽어 확인했습니다. `defaults.config.fsrs_params_6`이고 21개입니다 (`OW`, S4 smoke test, 2026-12-17).

### 6-5. 되돌리기

- 기본값 전환: 쉽습니다. 설정 상수입니다.
- 이미 쌓인 기록: `sched` 필드가 있어 섞인 기록을 구분할 수 있습니다 (V1:1035).
- 교사 고정 기능 추가: 보통입니다. preset에 선택 필드를 더하면 됩니다. 단 강제할 수 없다는 한계는 남습니다.
- 사용자가 게이트 없이 FSRS 기본을 원하면: 쉽습니다. 게이트 조건만 끕니다.

## 7. 결정 10. 첫 릴리스 기능 범위

**[사용자 선택 대기]** 이 결정은 R과 P에서 같은 값입니다. 단 R에서는 읽기 전용이 구조로 보장됩니다.

### 7-1. 제안

1. 학습자 모드의 콘텐츠는 읽기 전용입니다. 이는 `DEC`의 확정 모델(교사가 카드를 만든다)과 같습니다.
2. 노트 추가와 편집은 교사 모드 기능입니다. 교사 모드는 운영자 리포에 write 권한이 있는 계정에서만 켜집니다 (TR:C11).
3. .apkg 가져오기는 단방향입니다. V11과 V18을 모두 P0로 지원합니다 (D2, TR:H5).
4. 스케줄링과 복습 기록이 들어 있는 .apkg는 스케줄링을 버리고 새 카드로 가져옵니다 (TR:R-prior-8 기본안).
5. 기존 Anki 컬렉션의 복습 기록 가져오기는 P1입니다 (V1:471, Phase 5).
6. .apkg 내보내기는 P2입니다. 첫 릴리스에서 약속하지 않습니다.
7. 학습자 개인 overlay 노트는 0.1과 0.2에 넣지 않습니다. Phase 5 이후에 별도로 설계합니다.

### 7-2. 이유

- v1은 "학습자는 콘텐츠 편집 불가"와 Phase 3의 노트 추가/편집 약속이 충돌합니다 (TR:X16). 교사 모드로 한정하면 둘 다 맞습니다.
- 확정 모델은 "교사가 카드를 만든다"입니다 (`DEC`).
- R에서는 학습자에게 운영자 리포 권한이 없어, 콘텐츠 변경이 불가능합니다 (`PRF-AP` 옵션 (3)).
- P에서는 학습자가 fork의 deck 파일을 고칠 수 있습니다. 검증기가 `learners/<id>/` 밖 변경을 거부하므로 main에는 반영되지 않습니다 (`PRF-VA` 권고 3).
- 스케줄 상태가 있는 .apkg를 합성 `manual` 이벤트로 바꾸는 방식은 P1 범위입니다. 통계가 카드 상태를 필요로 하기 때문입니다 (TR:R-prior-8).
- V18 가져오기는 기본 내보내기 형식이라 뺄 수 없습니다 (V1:2408).
- V18 범위는 v1보다 큽니다. unicase collation, protobuf blob 6종, zstd, anki21 우선 규칙이 있습니다 (TR:H5). Phase 3 예산은 15~18일로 다시 잡습니다.

### 7-3. 영향

- Phase 3 UI 12일 중 노트 편집 화면은 교사 모드에만 필요합니다. 줄어드는 일수는 모르겠습니다.
- 이 결정은 `card-db-schema.md`의 `review_comment`와 `note_evidence`에 영향이 없습니다. 이 둘은 결정 4에서 다룹니다.
- 가져온 제3자 덱의 게시는 결정 11 질문입니다.

### 7-4. 되돌리기

- overlay 추가: 보통입니다. 폴더 구조를 바꾸지 않고 이벤트 `v`를 올려 확장할 수 있는지는 미검증입니다.
- 내보내기 추가: 쉽습니다. repo에서 .apkg를 만드는 단방향 변환입니다 (AM07).
- 복습 기록 가져오기: 보통입니다. 장치 id `import-<sha8>` 규칙이 이미 있습니다 (V1:618).

## 8. 결정 11. 법적 검토 (open)

**[사용자 선택 대기]** R과 P는 법적 위험이 다릅니다. P는 학습 기록이 공개됩니다.

이 절은 법적 결론을 내리지 않습니다.
변호사나 전문가에게 물을 질문과 그때까지의 임시 안전장치만 적습니다.

### 8-1. 질문 목록

전문가에게 물을 질문 목록은 공개하지 않습니다. 비공개 저장소에 있습니다.

### 8-3. 이 결정이 막는 것

- 공개 배포.
- 가져온 덱의 게시.
- 미성년자 학습자의 등록.
- 프로필 P의 실학습자 데이터 사용.

### 8-4. 임시 안전장치

| 안전장치 | 내용 | 근거 |
|---|---|---|
| 배포 범위 | 법적 검토 전에는 초청한 소수의 성인 학습자에게만 배포. 공개 릴리스 없음 | 추측입니다: 소수의 기준은 정하지 않음 |
| 미성년자 | 등록하지 않음. 운영자가 `roster.yml`로 확인 | `DEC` 결정 3 명단 모델 |
| 프로필 P | 실학습자 데이터에 쓰지 않음. 합성 데이터 시험만 허용 | P는 학습 기록이 공개됨 (`PRF-VA`) |
| AGPL 이행 | 가장 보수적인 안으로 모두 이행 | 비용이 들지 않음 (`PK`) |
| 이행 항목 1 | 릴리스마다 소스 아카이브와 정확한 tag 링크 | `PK` |
| 이행 항목 2 | About 페이지에 소스 링크와 버전 문자열 | V1:866 |
| 이행 항목 3 | 설치 프로그램 안내문에 3년 서면 제안 문구 포함 | 질문 2의 답이 나올 때까지 |
| 이행 항목 4 | `LICENSE`, 생성한 서드파티 고지 파일, upstream 저작권 헤더 유지 | `PK`, V1:847 |
| 이행 항목 5 | relay가 `GET /`에서 소스 링크와 commit을 응답 | 추측입니다: section 13 대응용 |
| 의존성 | git 바이너리 번들 안 함, merge3 안 씀 | 결정 5 |
| oracle | `anki` wheel은 테스트 전용 group. `src/`에서 import 금지, 코드 vendoring 금지 | `OW` conditions |
| 가져온 덱 | 교사가 직접 만든 덱이나 이용 허락이 있는 덱만 게시 | 질문 14의 답이 나올 때까지 |
| 게시 확인 | 게시 흐름에 "이 덱을 공유할 권리가 있습니다" 확인 단계 | 추측입니다: 법적 효력은 모름 |
| 수집 최소화 | `DEC` 결정 2를 그대로 적용. 자유 입력, IP, 장치 이름, 위치는 수집하지 않음 | `DEC` 결정 2 |
| relay 로그 | IP를 로그에 남기지 않음 | 호스트별 가능 여부 미검증 |
| 동의 기록 | `profile.json`에 동의 버전과 시각 | `DEC` 결정 2 |
| 삭제 요청 | 받으면 `learners/<id>/`를 지우는 절차를 문서화. 이력 삭제는 답이 나온 뒤 | `DEC` 결정 2.5 |
| 동의 문구 언어 | 한국어와 영어를 함께 제공 | 결정 12 |

### 8-5. 확인해야 할 시점

- 법적 검토는 첫 외부 배포 전과 첫 실학습자 파일럿 전에 끝나야 합니다.
- 공개 릴리스를 만들 때 이 문서의 질문 1~13이 모두 답을 받아야 합니다.
- 실학습자 파일럿에는 질문 16~26이 필요합니다.

## 9. 결정 12. 제품 범위 소결정

**[사용자 선택 대기]** 호스팅 항목은 R과 P에서 다릅니다.

### 9-1. 제안

1. UI는 문자열 catalog로 만듭니다. 템플릿과 코드에 문장을 직접 쓰지 않습니다.
2. 0.1은 영어를 완성하고, 한국어는 동의 화면, 로그인, 오류, 동기화 상태 문구에 한해 제공합니다.
3. 나머지 한국어는 학습자의 주 언어가 한국어로 확인되면 0.2에서 제공합니다.
4. 공유 웹 UI 인스턴스는 호스팅하지 않습니다. 앱은 로컬에서만 동작합니다.
5. R을 고르면 relay API 서비스 1개를 운영자가 호스팅합니다. relay는 UI를 제공하지 않습니다.
6. OS 사용자당 활성 학습자 프로필은 1개입니다. 데이터 디렉터리는 숫자 GitHub id별로 나눕니다.

### 9-2. 이유

| 항목 | 이유 | 근거 |
|---|---|---|
| catalog | Anki의 Fluent 번역 체계는 쓰지 않음. 번역 파일의 재사용 가능 여부가 미확인 | V1:597-599 |
| 영어 완성 | v1이 영어 우선으로 계획함 | V1:598, V1:2497 |
| 한국어 일부 | 추측입니다: 동의 문구는 학습자가 이해하는 언어여야 함. 법적 요건은 모르겠습니다 | `DEC` 결정 2, 결정 11 |
| 한국어 범위 | 프로젝트 문서가 모두 한국어이나 학습자의 언어는 미검증 | `DEC` |
| UI 호스팅 없음 | AGPL section 13은 공유 인스턴스에 적용됨. 이를 피함 | V1:866 |
| relay 별도 | relay는 API만 제공하고 AGPL 소스 링크를 응답함 | 결정 11 안전장치 |
| 프로필 1개 | 한 OS 사용자에 여러 프로필이 필요한 요구가 확정된 적 없음 | V1:2492 |
| id별 디렉터리 | 다른 GitHub 계정으로 로그인해도 이벤트가 섞이지 않음 | `AU`, TR:C11 |

- 한국어 문구 공수는 약 2일입니다. 추측입니다: 문자열 수를 세지 않았습니다.
- 한국어 번역 품질은 사용자가 검토해야 합니다.

### 9-3. 프로필별 차이

| 항목 | 프로필 R | 프로필 P |
|---|---|---|
| 서버 호스팅 | relay 1개 | 없음 |
| 호스팅 선택 | 모르겠습니다. 서버리스 또는 소형 서버. 비교하지 않았습니다 | 해당 없음 |
| section 13 | relay에 소스 링크 응답으로 대응 | 해당 없음 |
| IP | relay 로그에서 제외 | GitHub만 봄 |

### 9-4. 되돌리기

- 한국어 확대: 쉽습니다. catalog에 항목만 더합니다.
- catalog 도입: Phase 1 웹 뼈대에서 하면 쉽습니다. 나중에 하면 모든 템플릿을 고쳐야 합니다.
- 다중 프로필: 보통입니다. id별 디렉터리가 이미 있어 UI와 선택 로직만 추가합니다.
- 공유 UI 호스팅: 어렵습니다. 인증, 세션, section 13, 저장 구조가 모두 바뀝니다 (V1:2496).

## 10. 통합 spike 목록

S4는 2026-12-17에 실행해 통과했습니다. 나머지 항목은 미검증입니다.
Phase 1에서 임시 GitHub 계정으로 확인합니다.

| ID | 확인할 것 | 프로필 | 결정 |
|---|---|---|---|
| S1 | dulwich로 토큰 인증 단일 브랜치 HTTPS push (실제 GitHub) | P, 교사 게시 | 5 |
| S2 | 설치 토큰으로 비공개 리포 archive 다운로드 | R | 5 |
| S3 | Python 3.14 표준 zstd가 PyInstaller 번들에서 동작. V18 .apkg 해제 | 공통 | 5 |
| S4 | `anki==26.11` smoke test 통과(2026-12-17, macOS arm64, Python 3.12~3.14): collection 생성, answer_card, V18 export, 기본 FSRS params 21개. ANKI_TEST_MODE=1 필수. 미검증은 Linux, Windows, Python 3.15, FSRS 복습 이력 카드 | 공통 | 5, 9 |
| S5 | frozen 앱이 깨끗한 Mac에서 격리(quarantine)된 다운로드로 시작하는 시간 | 공통 | 6 |
| S6 | Windows 빌드(pythonnet, WebView2)와 Smart App Control이 켜진 Windows 11 | 공통 | 6 |
| S7 | GitHub App 사용자 토큰으로 `GET /user`가 저장소 권한 없이 동작 | R | 7 |
| S8 | OAuth App `public_repo`로 fork 생성과 PR 생성 | P | 7 |
| S9 | refresh 회전과 동시 refresh 잠금 | 공통 | 7 |
| S10 | 토큰이 이 앱의 것인지 확인하는 endpoint | R | 7 |
| S11 | 설치 토큰으로 learner 브랜치에 commit하고 main에 병합. 동시 학습자 수에 따른 secondary rate limit | R | 7, 8 |
| S12 | `-c credential.helper=`와 askpass로 토큰이 Keychain에 남지 않는지 | P, 교사 게시 | 7 |
| S13 | FSRS parity 수치와 허용 오차 | 공통 | 9 |
| S14 | relay 호스트의 접근 로그에서 IP 제외 | R | 11, 12 |

## 11. v2 본문 반영 위치

| 결정 | 반영할 triage 항목 | 본문에서 고칠 곳 |
|---|---|---|
| 5 | TR:H5, F1, F8, F9, R-git-1, R-git-13, R-pkg-2, R-pkg-3 | `python_deps`, `package_layout`, gitsync, 위험 표 |
| 6 | TR:H15, F15, U7, R-pkg-4 ~ R-pkg-8 | Phase 1 CI 뼈대, Phase 3 lane C, 서명 항목, 위험 표 |
| 7 | TR:F10, R-git-7, F11 | 인증 절, Phase 4 gitsync, 동의 화면 |
| 8 | TR:X12, X13, X14, H13 | 요약, 단계별 계획 머리말, lane DAG |
| 9 | TR:C6, R13, M18, X17, H16 | scope 11번 FSRS 행, 데이터 매핑, 위험 표 |
| 10 | TR:X16, R-prior-8, H5 | Phase 3 산출물, scope 23번과 24번 |
| 11 | TR:R-git-13, R-pkg-14, R-prior-12, R10, H7 | Licensing 절, 위험 표, 동의 절 |
| 12 | TR:C11, 42번 i18n | 아키텍처 절, 웹 뼈대, 프로필 저장 구조 |

## 12. 이 문서가 확인하지 못한 것

- GitHub에 대한 모든 동작은 문서 읽기로만 확인했습니다. 자격 증명 없이 공개 문서와 API만 읽었습니다.
- 공수 수치, 달력 환산, 프로필별 공수 변화는 측정이 없습니다.
- Windows와 Linux 빌드, 서명, 공증, pywebview 창 동작은 실행하지 못했습니다.
- 표준 zstd가 3.14부터 있다는 사실은 `AM07`의 서술이며 직접 확인하지 않았습니다.
- 이 머신의 시스템 Python은 3.15.2입니다. `anki` wheel이 3.15에서 import되는지는 모르겠습니다 (`OW`).
- 법적 판단은 하나도 하지 않았습니다.
