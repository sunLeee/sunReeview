# sunReeview

Anki 방식의 간격 반복(spaced repetition) 암기 카드 앱을 순수 Python으로 다시 쓰는 프로젝트입니다.

교사가 카드 덱을 만들고, 학습자가 앱으로 복습하고, 운영자가 학습 기록을 확인합니다. 동기화에는 GitHub 로그인이 필요합니다. 로컬 학습은 로그인 없이 됩니다.

## 현재 상태

0.1 릴리스 후보 단계입니다. 상세한 상태표는 [0.1 점검표](docs/release/0.1-checklist.md)에 있습니다.

| 항목 | 상태 |
|---|---|
| 학습 | SM-2 기본, FSRS-6 선택, Anki 단축키를 지원합니다. |
| 가져오기 | `.apkg`(V11, V18), CSV, TSV, JSON, 폴더를 읽습니다. |
| 편집 | 노트 편집기와 LaTeX(KaTeX)가 있습니다. |
| 통계 | 개인 통계와 운영자 대시보드가 있습니다. |
| 동기화 | 선택 기능입니다. 로그인하고 동의한 뒤에만 보냅니다. |
| 확인한 환경 | macOS arm64입니다. Linux와 Windows는 CI 시험만 있습니다. |
| 미검증 | pywebview 창, Windows 실기, 실제 GitHub 장기 관찰입니다. |
| 공개 안내 | 동기화를 켜면 학습 기록이 인터넷에 공개되고 이력에서 지울 수 없습니다. |

공수 추정과 일정은 측정값이 아닙니다. 근거는 [계획 v2](docs/design/anki-port-plan-v2.md)에 있습니다.

## 가장 빠른 시작

저장소 폴더에서 한 번만 설치합니다.

```bash
uv tool install --editable .
```

이후에는 어느 폴더에서나 `sr`이나 `sunreeview`만 입력하면 앱이 열립니다.
`sr`을 찾지 못하면 `uv tool update-shell`을 실행하고 터미널을 다시 엽니다.
지울 때는 `uv tool uninstall sunreeview`를 씁니다.
설치하지 않고 저장소 폴더에서 `./sr`(Windows는 `sr.cmd`)을 실행해도 됩니다.

## 소스에서 시작

```bash
uv sync
uv run sunreeview
```

덱을 가져와 학습합니다. 자세한 내용은 [사용자 안내서](docs/user/README.md)에 있습니다.

| 안내 | 내용 |
|---|---|
| [설치](docs/user/install.md) | 실행 방법과 데이터 폴더 |
| [첫 실행](docs/user/first-run.md) | 처음 켰을 때 |
| [가져오기](docs/user/import.md) | 지원 형식 |
| [학습 단축키](docs/user/shortcuts.md) | Anki와 같은 키 |
| [동기화](docs/user/sync.md) | 켜는 법과 공개 경고 |
| [문제 해결](docs/user/troubleshooting.md) | 자주 만나는 문제 |

명령은 네 개입니다. `uv run sunreeview --help`로 확인합니다.

| 명령 | 뜻 |
|---|---|
| `serve` | 로컬 서버와 창을 시작합니다. 명령 없이 실행하면 이 명령입니다. |
| `ops init-records-repo` | 공개 기록 저장소의 뼈대를 만듭니다. |
| `verify` | 기록 폴더를 검사합니다. |
| `relay` | 프로필 R 릴레이 서버입니다. 선택 기능입니다. |

## 설계 한눈에 보기

| 항목 | 내용 |
|---|---|
| 역할 | 교사(카드 제작), 학습자(복습과 학습 기록), 운영자(기록 열람) |
| 교사 콘텐츠 | 노트당 JSON 파일 1개를 담은 덱 저장소 |
| 학습 기록 | append-only JSONL. 장치별 월 파일로 나눕니다. |
| 캐시 | SQLite. git에서 언제든 다시 만들 수 있는 일회용입니다. |
| 전송 | 프로필 P 확정(2026-12-17): 공개 운영자 리포, 학습자 fork와 PR, Actions 검증기. 서버 없음. 기록은 공개됩니다. [한 장 요약](docs/spec/profile-p.md) |
| 앱 형태 | 로컬 웹 앱(127.0.0.1). PyInstaller onedir 묶음을 만들 수 있습니다. |
| 가져오기 | Anki `.apkg`(V11과 V18), CSV, TSV, JSON, 폴더 |
| 스케줄러 | SM-2가 기본이고 FSRS-6을 선택할 수 있습니다. |

## 개발

필요한 것은 Python 3.11과 [uv](https://docs.astral.sh/uv/)입니다.

```bash
uv sync                                        # 환경 만들기
uv run pytest -q                               # 일반 시험 (oracle 제외)
uv run --group oracle pytest -m oracle -q      # Anki 26.11과 비교하는 시험
uv run ruff check . && uv run ruff format --check .
```

oracle 시험은 `anki==26.11` wheel을 설치해 실제 Anki와 결과를 비교합니다. 개발과 시험 전용입니다.

- `ANKI_TEST_MODE=1`이 필요합니다. 시험 코드가 자동으로 설정합니다. 없으면 간격에 무작위 흔들림이 생깁니다.
- 이 wheel은 AGPL입니다. 그래서 `src/`에서 `anki`와 `aqt`를 import하면 ruff가 막습니다.
- 검증한 환경은 macOS arm64입니다. Linux와 Windows는 CI로만 시험합니다.

## 문서

처음이면 [docs/design/README.md](docs/design/README.md)의 읽는 순서를 따릅니다.

| 문서 | 내용 |
|---|---|
| [결정 시트](docs/design/decision-sheet.md) | 지금 답해야 하는 결정 한 장 |
| [계획 v2 요약](docs/design/anki-port-plan-v2-summary.md) | 계획 요약본 |
| [결정 기록](docs/design/decisions.md) | 확정 결정, 위임 결정, 용어 |
| [데이터 계약](docs/design/data-contract.md) | 폴더, id, 이벤트 형식, 상태 모델. 코드의 명세입니다. |
| [프로필 P 요약](docs/spec/profile-p.md) | 전송 방식 한 장 요약, 역할별 절차, 공개 기록 안내 |
| [0.1 점검표](docs/release/0.1-checklist.md) | 릴리스 후보 점검과 남은 일 |
| [사용자 안내서](docs/user/README.md) | 설치, 가져오기, 단축키, 동기화 |
| [조사 원본](docs/research/README.md) | 계획의 근거가 된 조사 JSON |

## 라이선스

AGPL-3.0-or-later입니다. 자세한 내용은 [LICENSE](LICENSE)에 있습니다. Anki 소스를 참고해 포팅하므로 같은 라이선스를 씁니다.
