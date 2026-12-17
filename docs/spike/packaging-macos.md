# 패키징 spike: macOS arm64, Python 3.11 (Phase 1 Lane D)

상태: 2026-12-17에 이 머신에서 한 번 실행한 결과입니다. 다른 OS는 실행하지 않았습니다.
관련 계획: `docs/design/anki-port-plan-v2.md` 1.14절, 7.6절(Lane D, exit check 11과 12), 6절.

## 결론

| 미검증 항목 | 결과 | 범위 |
|---|---|---|
| PyInstaller 6.22.3 onedir 빌드가 Python 3.11에서 문제없는가 | **확인** | macOS arm64, 이 머신 한 대, 3회(3.11 2회, 3.12 1회) |
| 번들 안에서 `zoneinfo`가 `tzdata` 패키지만으로 동작하는가 (H15) | **확인** (macOS에서 시스템 경로를 비워 강제함) | Windows 실기는 아님. 아래 "남은 것"을 봅니다 |
| 번들 안에서 `zstandard`가 동작하는가 (S3) | **확인** | macOS arm64, Python 3.11.6, zstandard 0.26.0 |
| 번들 안에서 `sqlite3`의 deterministic `create_function`이 동작하는가 (U7) | **확인** | SQLite 3.42.0 (3.11 번들), 3.47.1 (3.12 번들) |
| 번들 크기 250 MB 이하 (추측입니다: 근거 없는 초기값) | **확인**: 34.3 MB | 3.11, `pywebview` 포함 |
| 첫 실행 지연 | **불일치 (계획 1.14의 "재현되지 않았다"와)**: 3.11 번들은 새로 만든 뒤 첫 실행이 4.5-9.3초 걸림 | 아래 "시작 시간" |

Windows와 Linux의 빌드, 창 모드(pywebview 창), 서명과 공증은 하지 않았습니다. "미확인"입니다.

## 환경

| 항목 | 값 |
|---|---|
| OS | macOS 14.7.5 (Darwin 23.6.0), arm64 |
| Python | 3.11.6 (python.org 프레임워크 빌드). 비교용으로 3.12.11 (uv가 받은 빌드) |
| PyInstaller | 6.22.3 (`uv.lock`의 `build` 그룹) |
| 빌드 환경 | `/tmp` 아래 새 디렉터리에 `uv venv --python 3.11`, 이어서 `uv sync --frozen --no-dev --no-editable --group build --extra desktop` |
| 추가 설치 | `tzdata`와 `zstandard`. 둘 다 이 spike의 탐침용입니다(앱 의존성이 아닙니다. `tzdata`는 Windows 전용 의존성이고 `zstandard`는 Phase 3 확정) |
| 진입점 | `packaging/entry.py` -> `sunreeview.web.launcher.main` (`sunreeview serve`와 같은 `serve` 하위 명령. `python -m sunreeview.web`도 같은 길입니다) |
| 실행 방식 | `NO_WINDOW=1`. 창은 열지 않았습니다 |
| 서명 | 하지 않음 (PyInstaller가 arm64용으로 붙이는 ad-hoc 서명만 있음) |

## 측정

번들 구성은 `dist/sunreeview/` 폴더(onedir)입니다. 실행 파일 `sunreeview`와 탐침 `sunreeview-probe`,
`_internal/`, `LICENSE`, `NOTICE`가 들어 있습니다.

| 항목 | Python 3.11.6 | Python 3.12.11 (참고) |
|---|---|---|
| 빌드 시간 (PyInstaller만) | 25.0초, 26.7초 (2회) | 17.7초 |
| 환경 만들기 (캐시 있음) | 0.5-1.7초 | 약 1초 |
| 번들 크기 | 34.3 MB (695개 파일) | 33.1 MB (634개 파일) |
| 번들 크기, 검토 반영 뒤 재측정 (3.11, 스키마 JSON 7개 포함, dev 패키지 제외) | 34.6 MB (702개 파일) | 측정하지 않음 |
| 번들 크기, `tzdata`와 `zstandard`를 설치하지 않은 빌드 (검토자 측정) | 32.6 MB (89개 파일) | 측정하지 않음 |
| `/health` 200까지 (새 번들의 첫 실행) | 9.3초, 4.5초, 4.9초 | 0.78초, 0.66초 |
| `/health` 200까지 (둘째 이후, 중앙값) | 0.17-0.22초 | 0.15-0.17초 |

번들 크기의 큰 항목 (3.11, KB 단위 `du` 값입니다): `python3.11` 8,552, `Python.framework` 6,884,
`libcrypto` 3,500, `tzdata` 2,572, `zstandard` 1,680, `objc` 1,136.
`webview`와 `objc`(pywebview의 macOS 의존)가 번들에 들어 있습니다. 창은 열어 보지 않았습니다.

### 시작 시간

- exit check 11의 기준은 "`/health` 200이 60초 안"입니다. 모든 실행이 통과했습니다.
- 3.11 번들만 새로 만든 직후(또는 새 위치로 복사한 직후) 첫 실행이 4.5-9.3초 걸렸습니다. 같은 번들의 둘째 실행부터는 0.2초 안팎입니다.
  3.12 번들은 첫 실행도 1초 안입니다.
- 계획 1.14는 "첫 실행 10초 지연은 재현되지 않았다"고 적었습니다. 이 spike에서는 3.11에서 재현됐습니다. 불일치입니다.
- 원인은 모릅니다. 추측입니다: macOS가 새 실행 파일과 python.org 프레임워크의 `libpython` 사본을 처음 열 때 하는 검사입니다. 확인하지 않았습니다.
  이 지연이 다른 Python 빌드(uv가 받은 3.11 등)에서도 나는지는 이 머신에 해당 빌드가 없어서 보지 못했습니다.
- 서명과 공증을 한 다운로드 빌드의 시작 시간은 Phase 6에서 다시 잽니다(계획 1.14).

## 번들 안에서 확인한 것

`sunreeview-probe`(스파이크 빌드에만 들어가는 실행 파일)가 번들 안에서 JSON으로 보고한 값입니다.

| 검사 | 결과 |
|---|---|
| `frozen` | `true`, Python 3.11.6 |
| `sqlite3` deterministic 함수와 식 색인 | 통과 (SQLite 3.42.0) |
| `zoneinfo`: `reset_tzpath(to=[])` 뒤 `Asia/Seoul` | 통과. `tzdata` 패키지의 IANA 2026f에서 읽음 |
| `zstandard` 압축과 해제 왕복 | 통과 (0.26.0) |
| 스키마 JSON 7개 (`sunreeview.events`가 읽는 파일) | 통과 (검토 반영 뒤 재측정, 7개 모두 있음) |

검사 방식: 탐침은 `zoneinfo.reset_tzpath(to=[])`로 시스템 시간대 경로를 비워서 `tzdata` 패키지만 남깁니다.
macOS 번들에서 한 시험이라 Windows의 경로를 흉내 낸 것입니다. Windows 실기는 아닙니다.
같은 방식의 소스 시험이 `tests/portability/test_zoneinfo_tzdata.py`에 있습니다. `tzdata`를 막으면 실패하는 대조 시험이 함께 있습니다.

## 검사 항목과 정리

| 항목 | 내용 |
|---|---|
| 번들 금지 목록 (LC-12) | 번들에서 `anki`, `aqt`, `_rsbridge`, `merge3`, `git`을 이름으로 찾았고 0건이었습니다. 스펙은 앞의 넷(`anki`, `aqt`, `_rsbridge`, `merge3`)을 `excludes`에도 넣습니다 (검토에서 `_rsbridge`가 빠진 것을 찾아 더했습니다) |
| dev 전용 패키지 | `pytest`, `_pytest`, `hypothesis`, `yaml`, `_yaml`이 번들에 있으면 `build.py`가 실패합니다. dev 그룹이 설치된 환경에서 빌드하면 `uvicorn.config`가 `yaml`을 불러와 PyYAML이 들어갔습니다(NOTICE에는 없음). 그래서 CI도 `--use-current-env`를 쓰지 않습니다 |
| 스키마 JSON | `src/sunreeview/schema/*.json` 7개를 스펙의 `datas`가 `sunreeview/schema`로 넣습니다(`events.py`가 `__file__` 옆에서 읽습니다). 탐침이 7개가 있는지 확인합니다 |
| 탐침 판정 | `build.py`는 탐침의 `sqlite3`와 스키마가 통과해야 성공합니다. `tzdata`와 `zstandard`는 빌드 환경에 설치했거나 `--require-tzdata`, `--require-zstandard`를 주면 번들 안에서 통과해야 합니다 |
| `LICENSE`, `NOTICE` | 번들 루트에 들어 있습니다. `NOTICE`는 `scripts/gen_notice.py`가 빌드 환경의 의존성에서 생성합니다 |
| onedir만 | 스펙은 `EXE(exclude_binaries=True)`와 `COLLECT`만 씁니다. onefile 경로가 없습니다 |
| 빌드 산출물 | 모두 `/tmp` 아래 새 디렉터리에 두었고 끝난 뒤 지웠습니다 |

## 다시 실행하는 법

```bash
# 새 Python 3.11 환경을 만들어 빌드하고 측정합니다. 결과는 OUT/result.json입니다.
uv run python packaging/build.py --out-dir /tmp/sunreeview-pkg-OUT --probe --install tzdata --install zstandard

# CI와 같은 명령: 탐침 결과가 나쁘면 빌드가 실패합니다.
uv run --no-sync python packaging/build.py --probe --keep --out-dir build-output \
  --install tzdata --install zstandard --require-tzdata --require-zstandard

# 지금 환경을 쓰려면(--use-current-env) dev 그룹이 없는 환경이어야 합니다. dev 패키지가 번들에 들어가면 실패합니다.
```

`build.py`의 종료코드는 0(성공), 1(빌드 또는 시작 실패, 금지 항목이나 dev 패키지 발견, 탐침 실패), 4(250 MB 초과)입니다.
`.github/workflows/packaging.yml`은 이 명령을 3 OS(macOS, Ubuntu 22.04, Windows)와 macOS Intel(최선 노력)에서 돌리는 초안입니다.
GitHub Actions에서 실행하지 못했고 YAML 문법만 확인했습니다.

## 남은 것 (미확인)

- Windows x64: PyInstaller 빌드, 번들 안 `tzdata`(실제 시스템 경로가 없는 환경), `pythonnet`와 WebView2, 파일 잠금과 `fsync`(K10). CI에서 처음 돌립니다.
- Linux(ubuntu-22.04): 빌드와 시작 시간. pywebview는 GTK3와 WebKit2 4.1이 필요합니다. 이 spike는 창을 열지 않아 영향이 없습니다.
- macOS Intel(`macos-15-intel`): 최선 노력입니다.
- macOS arm64 창 spike(파일 선택기, 다운로드, 드래그, `http://127.0.0.1` 로딩, 시스템 브라우저 로그인)는 이 작업 범위 밖이며 하지 않았습니다.
- 서명과 공증: 자리만 있습니다. `SUNREEVIEW_CODESIGN_IDENTITY`를 정하면 스펙이 `codesign_identity`로 넘깁니다. 예산 승인 전에는 쓰지 않습니다(위임 6).
- 번들 안 `dulwich`: 앱 의존성이 아직 아니라서 번들에 없습니다. 설치만 CI가 3 OS에서 확인합니다.
- 번들 크기는 `pywebview`를 포함하고 앱 코드가 작은 지금의 값입니다. Phase 3 이후 다시 잽니다.
