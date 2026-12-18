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
창 모드는 아직 사람이 확인하지 못했습니다.

## 실행 파일로 묶기

PyInstaller onedir 묶음을 만들 수 있습니다. 내려받을 배포 파일은 아직 없습니다.

```bash
uv sync --group build --extra desktop
uv run --no-sync python packaging/build.py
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
| macOS | `~/Library/Application Support/sunreeview` |
| Windows | `%APPDATA%\sunreeview` |
| Linux | `~/.local/share/sunreeview` (`XDG_DATA_HOME`가 있으면 그 아래) |

학습 기록은 이 폴더에 덧붙이기만 합니다. 폴더를 통째로 복사하면 백업이 됩니다.
