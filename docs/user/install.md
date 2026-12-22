# 설치

## 가장 빠른 시작

저장소 폴더에서 한 번만 설치합니다.

```bash
uv tool install --editable .
```

이후에는 어느 폴더에서나 `sr`이나 `sunreeview`만 입력하면 앱이 열립니다.
`sr`을 찾지 못하면 `uv tool update-shell`을 실행하고 터미널을 다시 엽니다.
지울 때는 `uv tool uninstall sunreeview`를 씁니다.
설치하지 않고 저장소 폴더에서 `./sr`(Windows는 `sr.cmd`)을 실행해도 됩니다.

## 필요한 것

- Python 3.11 이상과 [uv](https://docs.astral.sh/uv/)입니다.
- macOS에서 확인했습니다. Linux는 시험만 돌렸습니다. Windows는 CI로만 확인합니다.

## 앱으로 설치 (더블클릭)

터미널이 필요 없는 방법입니다. 선생님이 설치 파일을 직접 건네 줍니다.

### macOS

1. `sunReeview-<버전>-mac-arm64.dmg` 또는 `-mac-x64.dmg`를 엽니다.
   애플 메뉴의 "이 Mac에 관하여"에서 칩이 Apple이면 arm64, Intel이면 x64입니다.
2. 열린 창에서 `sunReeview.app`을 `Applications`로 끌어 놓습니다.
3. 응용 프로그램 폴더의 `sunReeview`를 더블클릭합니다. 창이 열리고 서버는 저절로 시작됩니다.
4. 새 버전은 같은 방법으로 덮어 설치합니다.

앱에 서명이 없어서 처음에는 "열 수 없습니다"가 나옵니다.
앱을 우클릭하고 "열기"를 고른 뒤 대화상자에서 다시 "열기"를 누릅니다.
최신 macOS에서는 대화상자에 "열기"가 없을 수 있습니다. 그러면 "완료"를 누르고
시스템 설정, "개인정보 보호 및 보안"으로 갑니다. 아래쪽의 "그래도 열기"를 누르고 한 번 더 "열기"를 누릅니다.
창을 닫으면 앱이 완전히 끝납니다. 이미 열려 있을 때 다시 실행하면 그 창이 앞으로 옵니다.

### Windows

1. `sunReeview-Setup-<버전>-win-x64.exe`를 실행합니다.
2. SmartScreen이 뜨면 "추가 정보"에서 "실행"을 누릅니다.
3. 설치가 끝나면 시작 메뉴의 `sunReeview`를 엽니다. 관리자 권한은 필요 없습니다.
4. 새 버전은 새 설치 파일을 실행해 덮어 설치합니다.
5. 지울 때는 설정, 앱, 설치된 앱에서 `sunReeview`를 제거합니다.
   학습 기록이 든 `%LOCALAPPDATA%\sunreeview` 폴더는 지워지지 않습니다. 기록까지 지우려면 그 폴더를 직접 지웁니다.

창은 설치된 Chrome의 앱 창으로 엽니다. Chrome이 없으면 Edge 앱 창을 씁니다.
둘 다 없으면 WebView2 창, 그다음 기본 웹 브라우저입니다.
Windows 앱은 아직 사람이 직접 확인하지 못했습니다.

### 문제가 생기면

오류는 데이터 폴더의 `logs/app.log`에 남습니다. 문의할 때 이 파일을 함께 보내 주십시오.
창 대신 브라우저가 열려도 앱은 같게 동작합니다.

### 창이 안 뜰 때

창은 아래 순서로 첫 번째로 되는 엔진을 씁니다. 모두 안 되면 기본 웹 브라우저가 열립니다.

| 환경 | 순서 |
|---|---|
| Windows | 설치된 Chrome 앱 창, Edge 앱 창, pywebview, 기본 브라우저 |
| macOS | pywebview, Chrome 앱 창, 기본 브라우저 |
| Linux | Chrome 또는 Chromium 앱 창, pywebview, 기본 브라우저 |

Chrome 앱 창은 주소창이 없는 별도 창입니다.
앱 전용 프로필(데이터 폴더의 `browser-profile`)을 쓰므로 평소 Chrome에 영향이 없습니다.
환경변수 `SUNREEVIEW_WINDOW`로 엔진을 정할 수 있습니다.
값은 `chrome`, `edge`, `webview`, `browser`, `auto`이고 기본은 `auto`입니다.
정한 엔진이 안 되면 기본 브라우저로 넘어갑니다.

```bash
SUNREEVIEW_WINDOW=browser sunreeview      # macOS, Linux
set SUNREEVIEW_WINDOW=edge & sunreeview   # Windows 명령 프롬프트
```

어떤 엔진을 시도했는지는 `logs/app.log`에 남습니다. 위치는 아래와 같습니다.

- macOS: `~/Library/Application Support/sunReeview/logs/app.log`
- Windows: `%LOCALAPPDATA%\sunreeview\logs\app.log`
- Linux: `~/.local/share/sunreeview/logs/app.log`

`SUNREEVIEW_DATA_DIR`을 지정했다면 그 폴더의 `logs/app.log`입니다.

## 소스에서 실행

```bash
git clone https://github.com/sunLeee/sunReeview.git
cd sunReeview
uv sync
uv run sunreeview
```

명령은 `serve`와 같습니다. 창이 열리거나 시스템 브라우저가 열립니다.

## 창으로 열기

창 모드는 선택 기능입니다. 아래처럼 `desktop` 추가 패키지를 설치합니다.

```bash
uv sync --extra desktop
uv run sunreeview
```

`pywebview`가 없거나 창이 열리지 않으면 시스템 브라우저로 열립니다.
macOS에서는 창 모드로 가져오기와 학습까지 확인했습니다.

## 실행 파일로 묶기

PyInstaller로 묶습니다. 결과는 `dist/sunreeview` 폴더입니다.
macOS와 Windows에서는 더블클릭하는 창 모드 실행 파일 `sunReeview`가 들어 있습니다.
콘솔용 `sunreeview-cli`는 검사와 `--version`에 씁니다.

```bash
uv sync --group build --extra desktop
uv run --no-sync python packaging/build.py
```

macOS에서 `--app`을 더하면 `dist/sunReeview.app`과 배포용 zip도 만듭니다.
zip은 `ditto -c -k --keepParent`로 만듭니다. 아이콘은 `packaging/make_icons.py`가 만듭니다.

```bash
uv run --no-sync python packaging/build.py --app --out-dir /tmp/sr-build
```

## 자주 쓰는 옵션

`uv run sunreeview serve --help`로 전체 목록을 봅니다.

| 옵션 | 뜻 |
|---|---|
| `--data-dir 폴더` | 데이터 폴더를 지정합니다. |
| `--port 번호` | 포트를 지정합니다. 기본 `0`은 빈 포트를 고릅니다. |
| `--demo` | 메모리의 예시 덱 두 개로 학습해 봅니다. 디스크에 쓰지 않습니다. |
| `--media-dir 폴더` | `/media/`로 내보낼 폴더입니다. |

환경 변수 `SUNREEVIEW_DATA_DIR`도 데이터 폴더를 바꿉니다. 창 없이 시작하려면 `NO_WINDOW=1`을 씁니다.

## 데이터 폴더

기본 위치는 아래와 같습니다.

| 운영체제 | 위치 |
|---|---|
| macOS | `~/Library/Application Support/sunReeview` |
| Windows | `%LOCALAPPDATA%\sunreeview` |
| Linux | `~/.local/share/sunreeview` (`XDG_DATA_HOME`가 있으면 그 아래) |

앱의 로그는 이 폴더의 `logs/app.log`입니다.
덱과 기록은 아래 이름으로 들어 있습니다.

| 이름 | 내용 |
|---|---|
| `local/deck/` | 가져온 덱, 노트, 노트 유형 |
| `local/learners/1/records/` | 동기화 전의 학습 기록(`events/`) |
| `local/learners/1/cache.sqlite` | 기록에서 다시 만드는 캐시 |
| `sunreeview/<GitHub 숫자 id>/` | 동기화에 동의한 뒤의 학습자 폴더. 안의 `records/`와 `cache.sqlite`는 위와 같습니다. |

학습 기록은 이 폴더에 덧붙이기만 합니다. 폴더를 통째로 복사하면 백업이 됩니다.
